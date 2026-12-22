#!/usr/bin/env python3
"""Render a self-contained particle flow field from a public GitHub calendar."""

import argparse
from dataclasses import dataclass
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
import re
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


WIDTH, HEIGHT = 860, 174
CYCLE_SECONDS = 72
TRANSIT_SECONDS = 3.1
TRACK_LENGTH = 1000


def event_pattern(days, levels):
    """A cyclic dash sequence containing exactly one short dash per contribution."""
    period = TRACK_LENGTH * CYCLE_SECONDS / TRANSIT_SECONDS
    positions = [
        period * (day_index + (event + .5) / entry.count) / len(days)
        for day_index, entry in enumerate(days)
        if entry.level in levels
        for event in range(entry.count)
    ]
    if not positions:
        return 0, '', 0.0, period
    following = positions[1:] + [positions[0] + period]
    # Round caps make each short dash look like a cell; the spacing preserves the daily event schedule.
    pattern = ' '.join(f'.06 {max(.01, right - left - .06):.3f}'
                       for left, right in zip(positions, following))
    return len(positions), pattern, positions[0], period


def render(days):
    total = sum(entry.count for entry in days)
    paths = [
        ('low', (1,), 'M63 69 C128 69 176 71 229 82 S270 87 291 87 H538 C579 87 614 32 659 32 H786'),
        ('medium', (2,), 'M63 87 C151 87 227 87 291 87 H786'),
        ('high', (3, 4), 'M63 105 C128 105 176 103 229 92 S270 87 291 87 H538 C579 87 614 142 659 142 H786'),
    ]
    streams = [(name, d, *event_pattern(days, levels)) for name, levels, d in paths]
    if sum(stream[2] for stream in streams) != total:
        raise ValueError('Particle stream does not match the contribution total.')
    svg = [f'''<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-labelledby="title description">
  <title id="title">GitHub activity as a microfluidic flow cytometry simulation</title>
  <desc id="description">{total:,} cells move through a hydrodynamic focusing channel, an optical detection region, and three collection outlets. Each cell is one public GitHub contribution. Its arrival time follows the actual contribution day, and its fluorescence group reflects that day's activity level.</desc>
  <defs>
    <linearGradient id="laser" x1="0" y1="0" x2="0" y2="1">
      <stop stop-color="#cf9258" stop-opacity=".12"/><stop offset=".48" stop-color="#e7af6d" stop-opacity=".83"/><stop offset="1" stop-color="#cf9258" stop-opacity=".14"/>
    </linearGradient>
    <style>
      .edge {{ stroke:#657f83; stroke-width:1.25; fill:none; stroke-linecap:round; stroke-linejoin:round; }}
      .glass {{ stroke:#657f83; stroke-width:1.15; fill:#748e91; fill-opacity:.075; }}
      .jacket {{ fill:none; stroke:#657f83; stroke-width:23; stroke-linecap:round; stroke-linejoin:round; opacity:.44; }}
      .lumen {{ fill:none; stroke:#ffffff; stroke-width:20; stroke-linecap:round; stroke-linejoin:round; }}
      .wall {{ fill:none; stroke:#729499; stroke-width:.75; stroke-linecap:round; opacity:.5; }}
      .optic {{ fill:#d5dfdd; stroke:#536f75; stroke-width:1; }}
      .beam {{ fill:none; stroke:#ae7542; stroke-width:1.15; opacity:.76; }}
      .signal {{ fill:none; stroke:#6a9e9c; stroke-width:.8; stroke-dasharray:2.1 3.5; opacity:.72; }}
      .membrane {{ fill:none; stroke-width:4.8; stroke-linecap:round; opacity:.94; }}
      .nucleus {{ fill:none; stroke-width:1.9; stroke-linecap:round; opacity:.92; }}
      .low.membrane {{ stroke:#438d83; }} .low.nucleus {{ stroke:#225b54; }}
      .medium.membrane {{ stroke:#c49250; }} .medium.nucleus {{ stroke:#775730; }}
      .high.membrane {{ stroke:#777eba; }} .high.nucleus {{ stroke:#494c86; }}
      @media (prefers-color-scheme:dark) {{
        .edge,.glass,.jacket {{ stroke:#759296; }} .glass {{ fill:#84a5a8; fill-opacity:.075; }}
        .lumen {{ stroke:#0d1117; }} .optic {{ stroke:#8ba5a8; fill:#30434a; }}
        .beam {{ stroke:#e7b276; }} .signal {{ stroke:#8ac4bd; }}
        .low.membrane {{ stroke:#78bca9; }} .low.nucleus {{ stroke:#345e57; }}
        .medium.membrane {{ stroke:#e1b77e; }} .medium.nucleus {{ stroke:#805c3a; }}
        .high.membrane {{ stroke:#a7a1d2; }} .high.nucleus {{ stroke:#575480; }}
      }}
      @media (prefers-reduced-motion:reduce) {{ .flow {{ animation:none !important; }} }}
    </style>
  </defs>
  <!-- Sample chamber, sheath-fluid inlets, optical flow cell and collection channels. -->
  <g>
    <path class="glass" d="M48 51 Q48 44 55 44 H126 Q157 44 181 58 L259 79 Q272 82 291 82 V92 Q272 92 259 95 L181 116 Q157 130 126 130 H55 Q48 130 48 123Z"/>
    <path class="edge" d="M58 44 V32 Q58 28 63 28 H82 Q87 28 87 32 V44 M58 130 V142 Q58 146 63 146 H82 Q87 146 87 142 V130"/>
    <path class="edge" d="M179 58 C175 49 173 40 173 29 V18 H195 V28 C195 42 203 49 220 58 L275 79 M179 116 C175 125 173 134 173 145 V156 H195 V146 C195 132 203 125 220 116 L275 95"/>
    <path class="wall" d="M66 59 H121 Q149 59 171 67 L258 83 M66 115 H121 Q149 115 171 107 L258 91"/>
    <rect class="glass" x="291" y="75" width="247" height="24" rx="4"/>
    <path class="wall" d="M300 81 H529 M300 93 H529"/>
    <path class="jacket" d="M538 87 C579 87 614 32 659 32 H771 M538 87 H771 M538 87 C579 87 614 142 659 142 H771"/>
    <path class="lumen" d="M538 87 C579 87 614 32 659 32 H771 M538 87 H771 M538 87 C579 87 614 142 659 142 H771"/>
    <g class="glass">
      <path d="M766 16 H800 Q808 16 808 24 V40 Q808 48 800 48 H766Z"/>
      <path d="M766 71 H800 Q808 71 808 79 V95 Q808 103 800 103 H766Z"/>
      <path d="M766 126 H800 Q808 126 808 134 V150 Q808 158 800 158 H766Z"/>
    </g>
    <path class="wall" d="M793 16 V48 M793 71 V103 M793 126 V158"/>
    <!-- A laser, focusing lens, forward detector and angled fluorescence detector. -->
    <path class="optic" d="M401 22 H439 V37 H401Z"/>
    <path class="edge" d="M407 22 V18 H433 V22 M412 28 H428"/>
    <path class="optic" d="M408 54 Q420 48 432 54 Q420 60 408 54Z"/>
    <rect x="416" y="37" width="8" height="96" fill="url(#laser)" opacity=".34"/>
    <path class="beam" d="M420 37 V133"/>
    <path class="optic" d="M408 120 Q420 114 432 120 Q420 126 408 120Z"/>
    <path class="optic" d="M400 136 H440 V151 H400Z"/>
    <path class="edge" d="M407 140 V147 M414 140 V147 M421 140 V147 M428 140 V147 M435 140 V147"/>
    <path class="signal" d="M423 85 L455 54 M423 87 L460 61"/>
    <path class="optic" d="M450 49 L461 45 L468 53 L457 61Z"/>
    <path class="edge" d="M468 53 L481 40 M475 35 L486 46 M478 32 L489 43"/>
    <circle cx="420" cy="87" r="10" fill="#dfa860" fill-opacity=".09" stroke="#dfa860" stroke-opacity=".39" stroke-width=".6"/>
  </g>
  <style>''']
    # Each repeating dash pattern follows actual event times; three animations replace thousands of moving DOM elements.
    for name, _, count, _, first, period in streams:
        if count:
            initial = -first - .80 * period
            svg.append(f'    @keyframes flow-{name} {{ from {{ stroke-dashoffset:{initial:.3f}; }} to {{ stroke-dashoffset:{initial-period:.3f}; }} }}')
            svg.append(f'    .flow-{name} {{ stroke-dashoffset:{initial:.3f}; animation:flow-{name} {CYCLE_SECONDS}s linear infinite; }}')
    svg.append('  </style>')
    for name, path, count, pattern, _, _ in streams:
        if count:
            svg.append(f'  <g data-activity-group="{name}" data-contributions="{count}">')
            svg.append(f'    <path class="flow flow-{name} membrane {name}" pathLength="{TRACK_LENGTH}" d="{path}" stroke-dasharray="{pattern}"/>')
            svg.append(f'    <path class="flow flow-{name} nucleus {name}" pathLength="{TRACK_LENGTH}" d="{path}" stroke-dasharray="{pattern}"/>')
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
