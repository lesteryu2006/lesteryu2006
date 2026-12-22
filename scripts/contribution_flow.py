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
CYCLE_SECONDS = 48.0
TRANSIT_SECONDS = 5.1
HOLD_SECONDS = 1.5
BACKGROUND = Path(__file__).resolve().parents[1] / 'assets' / 'cytometer-cutaway.png'

# The coordinates refer to the generated horizontal microfluidic cutaway before cropping.
# Fluorescence levels drive which collection vessel a sample reaches.
OUTLETS = {
    1: ('green', 'C1500 384 1610 267 1760 267 H1874', 1940, 265),
    2: ('amber', 'C1510 384 1660 374 1790 374 H1874', 1940, 374),
    3: ('violet', 'C1505 386 1620 474 1760 474 H1874', 1940, 475),
    4: ('violet', 'C1505 386 1620 474 1760 474 H1874', 1940, 475),
}


def cell_path(entry, index):
    color, outlet, tank_x, tank_y = OUTLETS[entry.level]
    inlet_y = 391 + (index % 5 - 2) * 17
    tank_x += (index % 5 - 2) * 11
    tank_y += (index % 5 - 2) * 7
    path = (f'M184 {inlet_y} C209 {inlet_y} 249 384 291 384 '
            'H502 C587 383 650 385 713 384 H1394 '
            f'{outlet} Q1900 {tank_y} {tank_x} {tank_y}')
    return color, path


def cell_size(entry):
    # One cell represents an active day; fluorescence/size encode the number of contributions.
    # The logarithm keeps a busy workday readable beside a one-contribution day.
    return .83 + .29 * min(1.0, math.log1p(entry.count) / math.log(100))


def animated_cell(entry, date_index, day_count, index):
    color, path = cell_path(entry, index)
    size = cell_size(entry)
    launch = CYCLE_SECONDS * (date_index + .5) / day_count
    begin = -(CYCLE_SECONDS - launch + .81 * CYCLE_SECONDS)
    travel = TRANSIT_SECONDS / CYCLE_SECONDS
    dwell = (TRANSIT_SECONDS + HOLD_SECONDS) / CYCLE_SECONDS
    fade = (TRANSIT_SECONDS + HOLD_SECONDS + .4) / CYCLE_SECONDS
    timing = f'dur="{CYCLE_SECONDS}s" begin="{begin:.3f}s" repeatCount="indefinite"'
    # The transport is deliberately magnified for legibility within the wide profile strip.
    return f'''    <g class="moving" data-contributions="{entry.count}" opacity="0">
      <animateMotion path="{path}" keyPoints="0;1;1" keyTimes="0;{travel:.5f};1" calcMode="linear" {timing}/>
      <animate attributeName="opacity" values="0;1;1;1;0;0" keyTimes="0;.004;{travel:.5f};{dwell:.5f};{fade:.5f};1" {timing}/>
      <g>
        <animateTransform attributeName="transform" type="scale" values="{1.48*size:.2f};{.91*size:.2f};{.88*size:.2f};{1.39*size:.2f};{1.39*size:.2f}" keyTimes="0;.013;.081;{travel:.5f};1" {timing}/>
        <circle r="22" fill="url(#flare-{color})" opacity="0">
          <animate attributeName="opacity" values="0;0;.91;0;0" keyTimes="0;.049;.054;.059;1" {timing}/>
        </circle>
        <use href="#cell-{color}"/>
      </g>
    </g>'''


def render(days):
    active = [(i, entry) for i, entry in enumerate(days) if entry.count]
    total = sum(entry.count for entry in days)
    background = base64.b64encode(BACKGROUND.read_bytes()).decode('ascii')
    gradients = {
        'green': ('#eefcbd', '#b5ee76', '#5cab64', '#397956'),
        'amber': ('#fff2c1', '#f8ce7e', '#e49044', '#a56538'),
        'violet': ('#e9e6ff', '#c6adf8', '#9a76dd', '#64569b'),
    }
    svg = [f'''<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" viewBox="10 148 2150 431" role="img" aria-labelledby="title description">
  <title id="title">Flow cytometry cutaway, animated with GitHub activity</title>
  <desc id="description">A realistic microfluidic instrument illustration showing cell focusing, laser interrogation and fluorescence-based collection. Each simulated cell represents an active contribution day, and its fluorescence and size reflect that day's contribution count. The public calendar contains {total:,} contributions across {len(active)} active days. Particles are magnified for visibility.</desc>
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
    svg.append('  </defs>')
    svg.append(f'  <image x="10" y="148" width="2150" height="431" preserveAspectRatio="none" href="data:image/png;base64,{background}"/>')
    # A static few sample cells keep the cutaway understandable with reduced motion.
    svg.append('  <g class="still">')
    for index, (_, entry) in enumerate(active[:6]):
        color, _ = cell_path(entry, index)
        x, y = 158 + (index % 3) * 32, 384 + (index // 3) * 31
        svg.append(f'    <use href="#cell-{color}" transform="translate({x} {y}) scale(1.05)"/>')
    for level, (_, _, tank_x, tank_y) in OUTLETS.items():
        if level == 4:
            continue
        color = OUTLETS[level][0]
        svg.append(f'    <use href="#cell-{color}" transform="translate({tank_x} {tank_y+7}) scale(1.1)"/>')
    svg.append('  </g>')
    svg.extend(animated_cell(entry, date_index, len(days), index)
               for index, (date_index, entry) in enumerate(active))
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
