#!/usr/bin/env python3
"""Render a self-contained particle flow field from a public GitHub calendar."""

import argparse
import base64
from dataclasses import dataclass
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
import re
import math
import subprocess
from urllib.parse import quote


@dataclass(frozen=True)
class Day:
    date: date
    level: int
    count: int


class ContributionCalendar(HTMLParser):
    """Read the day cells and their accessible counts from GitHub's calendar."""

    def __init__(self):
        super().__init__()
        self.cells = {}
        self.counts = {}
        self.tooltip = None
        self.tooltip_text = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'td' and 'data-date' in attrs and 'data-level' in attrs:
            self.cells[attrs['id']] = (date.fromisoformat(attrs['data-date']), int(attrs['data-level']))
        if tag == 'tool-tip' and attrs.get('for', '').startswith('contribution-day-component-'):
            self.tooltip = attrs['for']
            self.tooltip_text = []

    def handle_data(self, text):
        if self.tooltip is not None:
            self.tooltip_text.append(text)

    def handle_endtag(self, tag):
        if tag == 'tool-tip' and self.tooltip is not None:
            text = ' '.join(self.tooltip_text).strip()
            count = re.search(r'^(\d[\d,]*) contributions?\b', text)
            if count:
                self.counts[self.tooltip] = int(count.group(1).replace(',', ''))
            elif text.lower().startswith('no contributions'):
                self.counts[self.tooltip] = 0
            self.tooltip = None

    def days(self):
        if set(self.cells) != set(self.counts):
            raise ValueError('GitHub calendar counts are incomplete.')
        days = sorted(
            (Day(day, level, self.counts[cell]) for cell, (day, level) in self.cells.items()),
            key=lambda entry: entry.date,
        )
        if not 350 <= len(days) <= 370:
            raise ValueError(f'Unexpected calendar length: {len(days)} days.')
        if any((b.date - a.date).days != 1 for a, b in zip(days, days[1:])):
            raise ValueError('GitHub calendar dates are not consecutive.')
        if any(not 0 <= entry.level <= 4 or (entry.count == 0) != (entry.level == 0) for entry in days):
            raise ValueError('GitHub calendar activity levels are inconsistent.')
        return days


def load_calendar(username, input_file=None):
    if input_file:
        html = input_file.read_text(encoding='utf-8')
    else:
        url = f'https://github.com/users/{quote(username, safe="")}/contributions'
        html = subprocess.check_output(
            ['curl', '--fail', '--silent', '--show-error', '--location', '--retry', '2',
             '--max-time', '30', url],
            text=True, encoding='utf-8',
        )
    parser = ContributionCalendar()
    parser.feed(html)
    return parser.days()


WIDTH, HEIGHT = 860, 172
CYCLE_SECONDS = 72.0
TRANSIT_SECONDS = 5.4
HOLD_SECONDS = 1.8
BACKGROUND = Path(__file__).resolve().parents[1] / 'assets' / 'cytometer-cutaway.png'

# The coordinates below are traced from the actual glass lumens in the background artwork.
# Use short, measured segments instead of a single approximating curve that cuts across tubing.
COMMON_PATH = [(247, 384), (350, 384), (504, 384), (706, 385),
               (900, 385), (1077, 385), (1260, 385), (1392, 385)]
UPPER_PATH = [(1392, 385), (1425, 379), (1450, 376), (1475, 371),
              (1500, 365), (1525, 357), (1550, 348), (1575, 337),
              (1600, 324), (1625, 311), (1650, 298), (1675, 286),
              (1700, 276), (1725, 270), (1750, 266), (1775, 265),
              (1810, 265), (1895, 265)]
MIDDLE_PATH = [(1392, 385), (1425, 384), (1450, 384), (1475, 383),
               (1500, 381), (1525, 379), (1550, 376), (1575, 374),
               (1600, 372), (1650, 371), (1700, 370), (1750, 370),
               (1810, 372), (1895, 372)]
LOWER_PATH = [(1392, 385), (1425, 393), (1450, 397), (1475, 402),
              (1500, 408), (1525, 416), (1550, 425), (1575, 436),
              (1600, 447), (1625, 458), (1650, 467), (1675, 473),
              (1700, 476), (1725, 477), (1750, 477), (1810, 476), (1895, 476)]
OUTLETS = {
    1: ('green', UPPER_PATH, 280),
    2: ('amber', MIDDLE_PATH, 387),
    3: ('violet', LOWER_PATH, 491),
    4: ('violet', LOWER_PATH, 491),
}


def polyline(points):
    return 'M' + ' L'.join(f'{x} {y}' for x, y in points)


def fluid_mask():
    # The mask hides cells at opaque fittings and prevents any part of a cell from
    # appearing outside the sample bottle, glass channel, or collection vessel.
    paths = [COMMON_PATH, UPPER_PATH, MIDDLE_PATH, LOWER_PATH]
    svg = ['    <mask id="fluid-lumen" maskUnits="userSpaceOnUse" maskContentUnits="userSpaceOnUse" x="10" y="148" width="2150" height="431" style="mask-type:luminance">',
           '      <rect x="10" y="148" width="2150" height="431" fill="black"/>',
           '      <rect x="122" y="368" width="132" height="100" rx="10" fill="white"/>']
    for path in paths:
        svg.append(f'      <path d="{polyline(path)}" fill="none" stroke="white" stroke-width="10.5" stroke-linecap="round" stroke-linejoin="round"/>')
    for y in (228, 335, 440):
        svg.append(f'      <rect x="1904" y="{y}" width="95" height="65" rx="8" fill="white"/>')
    # Couplings are opaque. A cell should disappear while crossing them and reappear in the next glass segment.
    fittings = [(269, 364, 87, 39), (880, 353, 36, 60), (1224, 353, 42, 60),
                (1811, 245, 85, 41), (1811, 349, 85, 45), (1811, 454, 85, 45)]
    for x, y, width, height in fittings:
        svg.append(f'      <rect x="{x}" y="{y}" width="{width}" height="{height}" fill="black"/>')
    svg.append('    </mask>')
    return '\n'.join(svg)


def cell_path(entry, index):
    color, outlet, tank_y = OUTLETS[entry.level]
    inlet_y = 406 + (index % 5 - 2) * 10
    inlet_x = 171 + (index % 3) * 12
    tank_x = 1950 + (index % 5 - 2) * 9
    tank_y += (index % 3 - 1) * 7
    path = (f'M{inlet_x} {inlet_y} Q222 {inlet_y} 247 384 '
            + ' L'.join([''] + [f'{x} {y}' for x, y in COMMON_PATH[1:] + outlet[1:]])
            + f' Q1919 {outlet[-1][1]} {tank_x} {tank_y}')
    return color, path


def packet_size(count):
    # Daily bursts are compressed logarithmically so busy days remain legible.
    return min(7, 1 + int(math.log2(count)))


def starting_phase(days):
    # Begin around a real period with diverse activity levels so sorting is visible
    # immediately. The complete rolling year then repeats in chronological order.
    window = 28
    def score(start):
        segment = days[start:start + window]
        groups = {min(entry.level, 3) for entry in segment if entry.count}
        return len(groups), sum(entry.count > 0 for entry in segment), sum(entry.count for entry in segment)
    best = max(range(len(days) - window + 1), key=score)
    return CYCLE_SECONDS * (best + window - 3) / len(days)


def animated_cell(entry, date_index, day_count, index, cell_index, count, phase):
    color, path = cell_path(entry, index + cell_index)
    day_slot = CYCLE_SECONDS / day_count
    launch = day_slot * (date_index + (cell_index + .5) / count)
    begin = -(CYCLE_SECONDS - launch + phase)
    travel = TRANSIT_SECONDS / CYCLE_SECONDS
    dwell = (TRANSIT_SECONDS + HOLD_SECONDS) / CYCLE_SECONDS
    fade = (TRANSIT_SECONDS + HOLD_SECONDS + .5) / CYCLE_SECONDS
    timing = f'dur="{CYCLE_SECONDS}s" begin="{begin:.3f}s" repeatCount="indefinite"'
    size = .91 + .09 * min(1.0, math.log1p(entry.count) / math.log(100))
    # Small cells in the capillary, magnified cells only in the roomy sample and collection vessels.
    narrow = .42 * size
    flash = travel * .515
    return f'''    <g class="moving" opacity="0">
      <animateMotion path="{path}" keyPoints="0;1;1" keyTimes="0;{travel:.6f};1" calcMode="linear" {timing}/>
      <animate attributeName="opacity" values="0;1;1;1;0;0" keyTimes="0;.0025;{travel:.6f};{dwell:.6f};{fade:.6f};1" {timing}/>
      <g>
        <animateTransform attributeName="transform" type="scale" values="{size:.3f};{narrow:.3f};{narrow:.3f};{size:.3f};{size:.3f}" keyTimes="0;{travel*.05:.6f};{travel*.967:.6f};{travel:.6f};1" {timing}/>
        <circle r="16" fill="url(#flare-{color})" opacity="0">
          <animate attributeName="opacity" values="0;0;.75;0;0" keyTimes="0;{flash-.002:.6f};{flash:.6f};{flash+.002:.6f};1" {timing}/>
        </circle>
        <use href="#cell-{color}"/>
      </g>
    </g>'''


def render(days):
    active = [(i, entry) for i, entry in enumerate(days) if entry.count]
    total = sum(entry.count for entry in days)
    background = base64.b64encode(BACKGROUND.read_bytes()).decode('ascii')
    phase = starting_phase(days)
    gradients = {
        'green': ('#eefcbd', '#b5ee76', '#5cab64', '#397956'),
        'amber': ('#fff2c1', '#f8ce7e', '#e49044', '#a56538'),
        'violet': ('#e9e6ff', '#c6adf8', '#9a76dd', '#64569b'),
    }
    svg = [f'''<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" viewBox="10 148 2150 431" role="img" aria-labelledby="title description">
  <title id="title">Flow cytometry cutaway, animated with GitHub activity</title>
  <desc id="description">A realistic microfluidic instrument illustration showing cell focusing, laser interrogation and fluorescence-based collection. Each pulse of cells represents one active contribution day in chronological order. Packet size is logarithmically scaled to the day's contribution count, and fluorescence indicates its activity level. The public calendar contains {total:,} contributions across {len(active)} active days. Cells are confined to the fluid paths.</desc>
  <defs>
    <style>
      .still {{ display:none; }}
      @media (prefers-reduced-motion:reduce) {{ .moving {{ display:none; }} .still {{ display:inline; }} }}
    </style>''']
    for name, (light, middle, border, nucleus) in gradients.items():
        svg.append(f'''    <radialGradient id="membrane-{name}" cx=".32" cy=".29" r=".81">
      <stop stop-color="{light}"/><stop offset=".43" stop-color="{middle}"/><stop offset=".86" stop-color="{border}"/><stop offset="1" stop-color="{nucleus}"/>
    </radialGradient>
    <radialGradient id="flare-{name}">
      <stop stop-color="{light}" stop-opacity=".9"/><stop offset=".48" stop-color="{middle}" stop-opacity=".42"/><stop offset="1" stop-color="{middle}" stop-opacity="0"/>
    </radialGradient>
    <g id="cell-{name}">
      <circle r="10.8" fill="url(#membrane-{name})" stroke="{light}" stroke-width="1.05"/>
      <ellipse cx="1" cy=".85" rx="5.7" ry="5.1" fill="{nucleus}" opacity=".82"/>
      <ellipse cx="-.9" cy="-.7" rx="3.5" ry="2.7" fill="{middle}" opacity=".6"/>
      <circle cx="-5.5" cy="-2.5" r="1" fill="{light}" opacity=".9"/>
      <circle cx="5.5" cy="4.2" r=".8" fill="{light}" opacity=".82"/>
      <path d="M-6 -7Q-2 -10 2 -9" fill="none" stroke="white" stroke-width="1.15" opacity=".72" stroke-linecap="round"/>
    </g>''')
    svg.append(fluid_mask())
    svg.append('  </defs>')
    svg.append(f'  <image x="10" y="148" width="2150" height="431" preserveAspectRatio="none" href="data:image/png;base64,{background}"/>')
    # One stationary mask clips the entire overlay in apparatus coordinates.
    svg.append('  <g mask="url(#fluid-lumen)">')
    svg.append('  <g class="still">')
    for index, (_, entry) in enumerate(active[:6]):
        color, _ = cell_path(entry, index)
        x, y = 158 + (index % 3) * 32, 391 + (index // 3) * 31
        svg.append(f'    <use href="#cell-{color}" transform="translate({x} {y}) scale(.95)"/>')
    for level in (1, 2, 3):
        color, _, tank_y = OUTLETS[level]
        svg.append(f'    <use href="#cell-{color}" transform="translate(1947 {tank_y}) scale(.95)"/>')
    svg.append('  </g>')
    for index, (date_index, entry) in enumerate(active):
        count = packet_size(entry.count)
        svg.append(f'  <g data-date="{entry.date.isoformat()}" data-contributions="{entry.count}" data-cells="{count}">')
        svg.extend(animated_cell(entry, date_index, len(days), index, member, count, phase)
                   for member in range(count))
        svg.append('  </g>')
    svg.append('  </g>')
    svg.append('</svg>')
    return '\n'.join(svg) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--user', default='lesteryu2006')
    parser.add_argument('--output', type=Path, default=Path('assets/contribution-flow.svg'))
    parser.add_argument('--input', type=Path, help='Use a saved public calendar HTML for reproducible previews.')
    args = parser.parse_args()
    days = load_calendar(args.user, args.input)
    result = render(days)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(result, encoding='utf-8')
    print(f'Rendered {len(days)} days and {sum(entry.count for entry in days):,} contributions to {args.output}.')


if __name__ == '__main__':
    main()
