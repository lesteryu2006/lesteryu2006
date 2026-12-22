#!/usr/bin/env python3
"""Render a self-contained particle flow field from a public GitHub calendar."""

import argparse
from dataclasses import dataclass
from datetime import date, timedelta
from html.parser import HTMLParser
import math
from pathlib import Path
import re
import subprocess
from urllib.parse import quote
from xml.sax.saxutils import escape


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


WIDTH, HEIGHT = 860, 222
LEFT, RIGHT = 52, 822
TOP, DAY_SPACING = 86, 14
COLORS = ['#41556d', '#408fa8', '#42bdbd', '#70d9ea', '#b8f4ff']
RADII = [1.8, 3.2, 3.7, 4.3, 5.0]


def grid_position(day, start, week_count):
    offset = (day - start).days
    column, row = divmod(offset, 7)
    return LEFT + column * (RIGHT - LEFT) / max(1, week_count - 1), TOP + row * DAY_SPACING


def weekly_field(days, start, week_count):
    """Smooth activity density and its vertical center across nearby weeks."""
    weights = [0.0] * week_count
    moments = [0.0] * week_count
    for entry in days:
        week, row = divmod((entry.date - start).days, 7)
        weight = math.log1p(entry.count)
        weights[week] += weight
        moments[week] += weight * (TOP + row * DAY_SPACING)
    maximum = max(max(weights), 1)
    centers, densities = [], []
    for week in range(week_count):
        neighbors = range(max(0, week - 2), min(week_count, week + 3))
        kernel = [math.exp(-0.5 * ((other - week) / 1.05) ** 2) for other in neighbors]
        mass = sum(weights[other] * factor for other, factor in zip(neighbors, kernel))
        moment = sum(moments[other] * factor for other, factor in zip(neighbors, kernel))
        centers.append(moment / mass if mass else TOP + 3 * DAY_SPACING)
        densities.append(min(1, mass / (maximum * sum(kernel))))
    return centers, densities


def interpolate(values, position):
    low = int(position)
    high = min(low + 1, len(values) - 1)
    mix = position - low
    return values[low] * (1 - mix) + values[high] * mix


def streamline(index, centers, densities):
    """Trace a flowing particle path that bends toward local activity peaks."""
    base = TOP - 6 + index * 6.4
    y = base
    points = []
    for sample in range(154):
        progress = sample / 153
        x = LEFT - 13 + progress * (RIGHT - LEFT + 26)
        week = progress * (len(centers) - 1)
        density = interpolate(densities, week)
        center = interpolate(centers, week)
        wave = math.sin(progress * 10.5 + index * 0.51) * (4 + 9 * density)
        curl = math.sin(progress * 21 - index * 0.36) * (1.5 + 4 * density)
        target = base + (center - base) * density * 0.32 + wave + curl
        y += (target - y) * 0.25
        points.append((x, y))
    return 'M' + ' '.join(f'{x:.2f},{y:.2f}' for x, y in points)


def render(days):
    first, last = days[0].date, days[-1].date
    start = first - timedelta(days=(first.weekday() + 1) % 7)
    week_count = (last - start).days // 7 + 1
    centers, densities = weekly_field(days, start, week_count)
    total = sum(entry.count for entry in days)
    active = sum(entry.count > 0 for entry in days)
    period = f'{first:%b %Y} – {last:%b %Y}'
    svg = [f'''<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-labelledby="title description">
  <title id="title">GitHub contribution flow field</title>
  <desc id="description">{escape(period)}: {total:,} contributions on {active} active days. Each dot represents a day. Animated particle paths bend toward nearby activity.</desc>
  <defs>
    <linearGradient id="panel" x1="0" y1="0" x2="1" y2="1">
      <stop stop-color="#23354a"/><stop offset=".52" stop-color="#132337"/><stop offset="1" stop-color="#101e30"/>
    </linearGradient>
    <radialGradient id="ambient">
      <stop stop-color="#48c3e0" stop-opacity=".18"/><stop offset="1" stop-color="#48c3e0" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="stream" x1="0" y1="0" x2="1" y2="0">
      <stop stop-color="#6d8aeb" stop-opacity=".4"/><stop offset=".42" stop-color="#55dbdc"/><stop offset="1" stop-color="#7fafff" stop-opacity=".8"/>
    </linearGradient>
    <clipPath id="field"><rect x="38" y="76" width="796" height="107" rx="5"/></clipPath>
    <style>
      text {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; }}
      .static-stream {{ fill: none; stroke: url(#stream); stroke-width: .8; opacity: .42; }}
      .particle {{ fill: none; stroke: #94f1ff; stroke-linecap: round; stroke-width: 1.45; stroke-dasharray: 2 75 8 115; opacity: .82; animation: drift 7s linear infinite; }}
      .pulse {{ animation: pulse 3.8s ease-in-out infinite; }}
      @keyframes drift {{ to {{ stroke-dashoffset: -200; }} }}
      @keyframes pulse {{ 0%, 100% {{ opacity: .58; }} 50% {{ opacity: 1; }} }}
      @media (prefers-reduced-motion: reduce) {{ .particle {{ display: none; }} .pulse {{ animation: none; opacity: .82; }} }}
    </style>
  </defs>
  <rect x=".7" y=".7" width="858.6" height="220.6" rx="12" fill="url(#panel)" stroke="#425771" stroke-width="1.4"/>
  <text x="23" y="29" font-size="20" font-weight="650" fill="#eef8ff">Contribution flow</text>
  <text x="23" y="46" font-size="11.3" fill="#a2b6d1">Particle field driven by GitHub activity · {escape(period)}</text>
  <text x="835" y="29" text-anchor="end" font-size="22" font-weight="650" fill="#b8f4ff">{total:,}</text>
  <text x="835" y="46" text-anchor="end" font-size="11.3" fill="#a2b6d1">contributions · {active} active days</text>
  <rect x="38" y="76" width="796" height="107" rx="5" fill="#101c2a" fill-opacity=".66" stroke="#31445b" stroke-width=".7"/>
  <g clip-path="url(#field)">''']
    # Soft density highlights provide a static representation of the vector field.
    for week, density in enumerate(densities):
        if density > 0.27:
            x = LEFT + week * (RIGHT - LEFT) / max(1, week_count - 1)
            svg.append(f'    <ellipse cx="{x:.1f}" cy="{centers[week]:.1f}" rx="33" ry="42" fill="url(#ambient)" opacity="{density:.2f}"/>')
    for row in range(7):
        y = TOP + row * DAY_SPACING
        svg.append(f'    <path d="M38 {y}H834" stroke="#5f7693" stroke-width=".5" opacity=".12"/>')
    for i in range(17):
        path = streamline(i, centers, densities)
        svg.append(f'    <path class="static-stream" d="{path}"/>')
        if i % 2 == 0:
            delay = -(i * 1.43 % 9)
            svg.append(f'    <path class="particle" pathLength="1000" d="{path}" style="animation-duration:{6.1 + i * .28:.2f}s;animation-delay:{delay:.2f}s"/>')
    # Overlay the calendar's real day-level observations above the simulations.
    for entry in days:
        x, y = grid_position(entry.date, start, week_count)
        radius = RADII[entry.level]
        if entry.level >= 3:
            svg.append(f'    <circle cx="{x:.1f}" cy="{y:.1f}" r="{radius+2.5}" fill="{COLORS[entry.level]}" opacity=".13"/>')
        opacity = '.48' if entry.level == 0 else '.86'
        svg.append(f'    <circle cx="{x:.1f}" cy="{y:.1f}" r="{radius}" fill="{COLORS[entry.level]}" opacity="{opacity}"/>')
        if entry.level == 4:
            svg.append(f'    <circle class="pulse" cx="{x:.1f}" cy="{y:.1f}" r="{radius+1.6}" fill="none" stroke="{COLORS[entry.level]}" stroke-width=".65" style="animation-delay:-{(entry.date.toordinal()%29)*.13:.2f}s"/>')
    svg.append('  </g>')
    # Calendar labels use week-aligned positions and avoid month-label overlap.
    previous_x = -100
    for entry in days:
        if entry.date.day == 1:
            x, _ = grid_position(entry.date, start, week_count)
            if x - previous_x >= 31 and x < RIGHT - 6:
                svg.append(f'  <text x="{x:.1f}" y="69" font-size="10.5" fill="#b0c4d9">{entry.date:%b}</text>')
                previous_x = x
    for label, row in [('M', 1), ('W', 3), ('F', 5)]:
        svg.append(f'  <text x="27" y="{TOP+row*DAY_SPACING+3.6:.1f}" text-anchor="middle" font-size="10" fill="#99aec8">{label}</text>')
    svg.append('  <text x="23" y="207" font-size="10.5" fill="#a2b6d1">Each node is one day · Paths bend toward local activity.</text>')
    svg.append('  <text x="699" y="207" font-size="10.5" text-anchor="end" fill="#a2b6d1">Less</text>')
    for level, color in enumerate(COLORS):
        svg.append(f'  <circle cx="{716+level*18}" cy="203.2" r="{RADII[level]}" fill="{color}"/>')
    svg.append('  <text x="835" y="207" font-size="10.5" text-anchor="end" fill="#a2b6d1">More</text>')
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
