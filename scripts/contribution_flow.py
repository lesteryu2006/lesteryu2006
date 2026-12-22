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
ACTIVE_SECONDS = 80.0
TRANSIT_SECONDS = 6.15
HOLD_SECONDS = 2.8
DRAIN_START = 90.0
DRAIN_END = 94.5
CYCLE_SECONDS = 96.0
MAX_FILL_HEIGHT = 48.0
ROUTE_VARIANTS = 12
BACKGROUND = Path(__file__).resolve().parents[1] / 'assets' / 'cytometer-cutaway.png'

# Measured centers of the glass channels in the generated artwork. Each outlet
# departs the common channel at the actual three-way junction, under the connector.
TRUNK = [(247, 384), (350, 384), (504, 384), (706, 385),
         (900, 385), (1077, 385), (1260, 385), (1338, 385)]
UPPER_PATH = [(1338, 385), (1370, 381), (1400, 379), (1425, 377),
              (1450, 377), (1475, 375), (1500, 370), (1525, 363),
              (1550, 355), (1575, 345), (1600, 332), (1625, 318),
              (1650, 305), (1675, 292), (1700, 281), (1725, 274),
              (1750, 271), (1780, 270), (1810, 269), (1896, 269)]
MIDDLE_PATH = [(1338, 385), (1370, 385), (1400, 385), (1425, 385),
               (1450, 385), (1475, 385), (1500, 384), (1525, 382),
               (1550, 381), (1575, 379), (1600, 377), (1650, 373),
               (1700, 370), (1750, 369), (1810, 372), (1896, 372)]
LOWER_PATH = [(1338, 385), (1370, 389), (1400, 391), (1425, 392),
              (1450, 393), (1475, 395), (1500, 399), (1525, 404),
              (1550, 411), (1575, 419), (1600, 427), (1625, 438),
              (1650, 449), (1675, 459), (1700, 467), (1725, 472),
              (1750, 475), (1780, 475), (1810, 476), (1896, 476)]

# Three contribution intensity bins, each with its own physical outlet, vessel,
# and green shade. The reservoirs share no outlet masks.
SORTS = {
    'low': {'levels': (1,), 'path': UPPER_PATH, 'bounds': (1905, 230, 94, 65),
            'bottom': 292, 'color': '#aceebb', 'gradient': ('#e4ffe9', '#aceebb', '#6cc987', '#398653')},
    'medium': {'levels': (2,), 'path': MIDDLE_PATH, 'bounds': (1905, 337, 94, 65),
               'bottom': 399, 'color': '#4ac26b', 'gradient': ('#c5ffd0', '#4ac26b', '#2b9350', '#176635')},
    'high': {'levels': (3, 4), 'path': LOWER_PATH, 'bounds': (1905, 442, 94, 65),
             'bottom': 504, 'color': '#116329', 'gradient': ('#81e995', '#238636', '#116329', '#073b1a')},
}
LEVEL_TO_SORT = {level: name for name, sort in SORTS.items() for level in sort['levels']}


def path_through(points):
    """Convert measured points to tangent-continuous cubic segments."""
    commands = [f'M{points[0][0]} {points[0][1]}']
    for index in range(len(points) - 1):
        before = points[max(0, index - 1)]
        start = points[index]
        end = points[index + 1]
        after = points[min(len(points) - 1, index + 2)]
        # The neighboring points set the incoming/outgoing tangents. Restrict
        # the controls to the local segment for these closely traced channels.
        c1 = tuple(start[a] + (end[a] - before[a]) / 6 for a in range(2))
        c2 = tuple(end[a] - (after[a] - start[a]) / 6 for a in range(2))
        commands.append(f'C{c1[0]:.2f} {c1[1]:.2f} {c2[0]:.2f} {c2[1]:.2f} {end[0]} {end[1]}')
    return ' '.join(commands)


def fluid_mask(name, sort):
    # A separate mask for each shade ensures that a cell cannot show in a different
    # outlet or collector. Opaque metal couplings hide the cell during passage.
    x, y, width, height = sort['bounds']
    path = path_through(TRUNK + sort['path'][1:])
    svg = [f'    <mask id="lumen-{name}" maskUnits="userSpaceOnUse" maskContentUnits="userSpaceOnUse" x="10" y="148" width="2150" height="431" style="mask-type:luminance">',
           '      <rect x="10" y="148" width="2150" height="431" fill="black"/>',
           '      <rect x="125" y="370" width="128" height="95" rx="9" fill="white"/>',
           f'      <path d="{path}" fill="none" stroke="white" stroke-width="8.6" stroke-linecap="round" stroke-linejoin="round"/>',
           f'      <rect x="{x}" y="{y}" width="{width}" height="{height}" rx="7" fill="white"/>']
    fittings = [(269, 364, 87, 39), (880, 353, 36, 60), (1224, 353, 42, 60),
                (1811, 245, 85, 41), (1811, 349, 85, 45), (1811, 454, 85, 45)]
    for left, top, span, height in fittings:
        svg.append(f'      <rect x="{left}" y="{top}" width="{span}" height="{height}" fill="black"/>')
    svg.append('    </mask>')
    return '\n'.join(svg)


def cell_path(name, index):
    sort = SORTS[name]
    inlet_y = 406 + (index % 5 - 2) * 9
    inlet_x = 167 + (index % 4) * 10
    tank_x = 1937 + (index % 7) * 6
    tank_y = sort['bottom'] - 16 + (index % 4) * 2
    end_x, end_y = sort['path'][-1]
    points = [(inlet_x, inlet_y), (222, inlet_y - 2)] + TRUNK + sort['path'][1:]
    # Turn naturally down into the liquid, inside the matching glass vial.
    points += [(1916, end_y), (tank_x, tank_y)]
    return path_through(points)


def packet_size(count):
    # One chronological pulse per active day; a busier day makes a larger burst.
    return min(8, math.ceil(math.sqrt(count)))


def starting_phase(days):
    # Open on a real period with all three intensity classes visible, then continue
    # through the public calendar in chronological order.
    window = 28
    def score(start):
        segment = days[start:start + window]
        groups = {LEVEL_TO_SORT[entry.level] for entry in segment if entry.count}
        return len(groups), sum(entry.count > 0 for entry in segment), sum(entry.count for entry in segment)
    best = max(range(len(days) - window + 1), key=score)
    # Begin near the final arrivals so the natural emptying cycle is seen promptly.
    return max(ACTIVE_SECONDS * (best + window - 3) / len(days), DRAIN_START - 12)


def launch_time(day_index, day_count, member, count):
    """A small gap between chronologically ordered daily sample packets."""
    day_slot = ACTIVE_SECONDS / day_count
    return day_slot * (day_index + .11 + .75 * (member + .5) / count)


def collector_frames(entries, day_count, largest):
    """Integrate each contribution into its collector when its cell arrives."""
    arrivals = []
    for day_index, entry in entries:
        cells = packet_size(entry.count)
        volume = entry.count / cells
        for member in range(cells):
            arrivals.append((launch_time(day_index, day_count, member, cells) + TRANSIT_SECONDS, volume))
    arrivals.sort()
    frames = [(0.0, 0.0)]
    cumulative = 0.0
    for index, (arrival, volume) in enumerate(arrivals):
        following = arrivals[index + 1][0] if index + 1 < len(arrivals) else DRAIN_START
        # Keep the liquid steady between arrivals and ease the next increment into the vessel.
        rise = min(.18, .8 * (following - arrival))
        frames.append((arrival, MAX_FILL_HEIGHT * cumulative / largest))
        cumulative += volume
        frames.append((arrival + rise, MAX_FILL_HEIGHT * cumulative / largest))
    final_height = MAX_FILL_HEIGHT * cumulative / largest
    frames.append((DRAIN_START, final_height))
    # Smooth-step draining avoids a jump at the loop boundary.
    for step in range(1, 13):
        progress = step / 12
        drained = progress * progress * (3 - 2 * progress)
        frames.append((DRAIN_START + progress * (DRAIN_END - DRAIN_START), final_height * (1 - drained)))
    frames.append((CYCLE_SECONDS, 0.0))
    return frames


def liquid_paths(bottom, height):
    upper = bottom - height
    curve = min(4.5, .25 * height)
    meniscus = f'M1906 {upper:.3f} Q1952 {upper + curve:.3f} 1998 {upper:.3f}'
    body = f'{meniscus} L1998 {bottom} Q1952 {bottom + curve:.3f} 1906 {bottom}Z'
    return body, meniscus


def animated_collector(name, sort, entries, day_count, largest, phase):
    frames = collector_frames(entries, day_count, largest)
    key_times = ';'.join(f'{time / CYCLE_SECONDS:.7f}' for time, _ in frames)
    bodies, menisci = zip(*(liquid_paths(sort['bottom'], height) for _, height in frames))
    opacities = ';'.join(f'{min(.72, height * .22):.3f}' for _, height in frames)
    timing = f'dur="{CYCLE_SECONDS}s" begin="{-phase:.3f}s" repeatCount="indefinite" calcMode="linear" keyTimes="{key_times}"'
    total = sum(entry.count for _, entry in entries)
    final_height = MAX_FILL_HEIGHT * total / largest
    final_body, final_meniscus = liquid_paths(sort['bottom'], final_height)
    return f'''  <g data-collector="{name}" data-total="{total}" data-final-height="{final_height:.6f}" mask="url(#lumen-{name})">
    <g class="moving">
      <path d="{bodies[0]}" fill="{sort['color']}" opacity=".43">
        <animate attributeName="d" values="{';'.join(bodies)}" {timing}/>
      </path>
      <path d="{menisci[0]}" stroke="{sort['gradient'][0]}" stroke-width="1.3" fill="none" opacity="0">
        <animate attributeName="d" values="{';'.join(menisci)}" {timing}/>
        <animate attributeName="opacity" values="{opacities}" {timing}/>
      </path>
    </g>
    <g class="still">
      <path d="{final_body}" fill="{sort['color']}" opacity=".43"/>
      <path d="{final_meniscus}" stroke="{sort['gradient'][0]}" stroke-width="1.3" fill="none" opacity=".72"/>
    </g>
  </g>'''


def animated_cell(entry, name, day_index, day_count, index, member, count, phase):
    variant = (index + member) % ROUTE_VARIANTS
    launch = launch_time(day_index, day_count, member, count)
    begin = -(CYCLE_SECONDS - launch + phase)
    travel = TRANSIT_SECONDS / CYCLE_SECONDS
    dwell = (TRANSIT_SECONDS + HOLD_SECONDS) / CYCLE_SECONDS
    fade = (TRANSIT_SECONDS + HOLD_SECONDS + .65) / CYCLE_SECONDS
    timing = f'dur="{CYCLE_SECONDS}s" begin="{begin:.3f}s" repeatCount="indefinite"'
    size = .92 + .08 * min(1.0, math.log1p(entry.count) / math.log(100))
    narrow = .35 * size
    flash = travel * .53
    # Ease into the constriction, accelerate through the glass, and slow in the
    # collection liquid. The spline geometry keeps the direction continuous.
    return f'''    <g class="moving" opacity="0">
      <animateMotion keyPoints="0;.10;.76;1;1" keyTimes="0;{travel*.18:.6f};{travel*.72:.6f};{travel:.6f};1" calcMode="spline" keySplines=".37 0 .70 1;.24 .22 .76 .78;.25 .45 .80 1;0 0 1 1" {timing}><mpath href="#route-{name}-{variant}"/></animateMotion>
      <animate attributeName="opacity" values="0;1;1;1;0;0" keyTimes="0;.003;{travel:.6f};{dwell:.6f};{fade:.6f};1" {timing}/>
      <g>
        <animateTransform attributeName="transform" type="scale" values="{size:.3f};{narrow:.3f};{narrow:.3f};{size:.3f};{size:.3f}" keyTimes="0;{travel*.09:.6f};{travel*.94:.6f};{travel:.6f};1" {timing}/>
        <circle r="15" fill="url(#flare-{name})" opacity="0">
          <animate attributeName="opacity" values="0;0;.72;0;0" keyTimes="0;{flash-.002:.6f};{flash:.6f};{flash+.002:.6f};1" {timing}/>
        </circle>
        <use href="#cell-{name}"/>
      </g>
    </g>'''


def render(days):
    active = [(i, entry) for i, entry in enumerate(days) if entry.count]
    total = sum(entry.count for entry in days)
    background = base64.b64encode(BACKGROUND.read_bytes()).decode('ascii')
    phase = starting_phase(days)
    buckets = {name: [(i, entry) for i, entry in active if LEVEL_TO_SORT[entry.level] == name]
               for name in SORTS}
    bucket_counts = {name: sum(entry.count for _, entry in entries) for name, entries in buckets.items()}
    largest = max(1, *bucket_counts.values())
    svg = [f'''<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" viewBox="10 148 2150 431" role="img" aria-labelledby="title description">
  <title id="title">GitHub contribution flow cytometry</title>
  <desc id="description">Daily contribution packets flow through a transparent cytometry cutaway in chronological order. Light mint is low activity and sorts to the upper vial, vivid green is medium activity and sorts to the middle vial, and forest green is high activity and sorts to the bottom vial. Packet size reflects contribution count, with larger packets compressed for readability. Each collector fills as its daily contribution packets arrive, with liquid depth proportional to the actual number of contributions in that intensity class. All three collectors drain at the end of the cycle. The public calendar contains {total:,} contributions across {len(active)} active days.</desc>
  <defs>
    <style>
      .still {{ display:none; }}
      @media (prefers-reduced-motion:reduce) {{ .moving {{ display:none; }} .still {{ display:inline; }} }}
    </style>''']
    for name, sort in SORTS.items():
        light, middle, border, nucleus = sort['gradient']
        svg.append(f'''    <radialGradient id="membrane-{name}" cx=".31" cy=".28" r=".82">
      <stop stop-color="{light}"/><stop offset=".42" stop-color="{middle}"/><stop offset=".84" stop-color="{border}"/><stop offset="1" stop-color="{nucleus}"/>
    </radialGradient>
    <radialGradient id="flare-{name}">
      <stop stop-color="{light}" stop-opacity=".9"/><stop offset=".48" stop-color="{middle}" stop-opacity=".42"/><stop offset="1" stop-color="{middle}" stop-opacity="0"/>
    </radialGradient>
    <g id="cell-{name}">
      <circle r="10.8" fill="url(#membrane-{name})" stroke="{light}" stroke-width="1.1"/>
      <ellipse cx="1" cy=".85" rx="5.7" ry="5.1" fill="{nucleus}" opacity=".82"/>
      <ellipse cx="-.9" cy="-.7" rx="3.5" ry="2.7" fill="{middle}" opacity=".6"/>
      <circle cx="-5.5" cy="-2.5" r="1" fill="{light}" opacity=".9"/>
      <circle cx="5.5" cy="4.2" r=".8" fill="{light}" opacity=".82"/>
      <path d="M-6 -7Q-2 -10 2 -9" fill="none" stroke="white" stroke-width="1.15" opacity=".72" stroke-linecap="round"/>
    </g>''')
        svg.append(fluid_mask(name, sort))
        for variant in range(ROUTE_VARIANTS):
            svg.append(f'    <path id="route-{name}-{variant}" d="{cell_path(name, variant)}"/>')
    svg.append('  </defs>')
    svg.append(f'  <image x="10" y="148" width="2150" height="431" preserveAspectRatio="none" href="data:image/png;base64,{background}"/>')

    # Liquid level is an integrated count, synchronized with the cell arrivals.
    for name, sort in SORTS.items():
        if bucket_counts[name]:
            svg.append(animated_collector(name, sort, buckets[name], len(days), largest, phase))

    # The static reduced-motion view contains only cells in their own vessels.
    svg.append('  <g class="still">')
    for name in SORTS:
        sort = SORTS[name]
        svg.append(f'    <g mask="url(#lumen-{name})">')
        for index in range(min(4, len(buckets[name]))):
            svg.append(f'      <use href="#cell-{name}" transform="translate({1927+index*14} {sort["bottom"]-10+(index%2)*4}) scale(.72)"/>')
        svg.append('    </g>')
    svg.append('  </g>')

    # Separate stationary masks make it impossible for one sort to appear in another outlet.
    for name, entries in buckets.items():
        svg.append(f'  <g data-sort="{name}" mask="url(#lumen-{name})">')
        for date_index, entry in entries:
            count = packet_size(entry.count)
            svg.append(f'  <g data-date="{entry.date.isoformat()}" data-contributions="{entry.count}" data-cells="{count}">')
            svg.extend(animated_cell(entry, name, date_index, len(days), date_index, member, count, phase)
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
