#!/usr/bin/env python3
"""Render a self-contained particle flow field from a public GitHub calendar."""

import argparse
from dataclasses import dataclass
from datetime import date
from html.parser import HTMLParser
import math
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


WIDTH, HEIGHT = 860, 172
TAU = 2 * math.pi


def add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def scale(factor, vector):
    return tuple(factor * value for value in vector)


def subtract(a, b):
    return add(a, scale(-1, b))


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def unit(vector):
    return scale(1 / math.sqrt(sum(value * value for value in vector)), vector)


def centerline(t, modulation):
    """A closed (2, 3) torus knot, gently warped by the activity signal."""
    radius = 2.15 + (0.67 + modulation) * math.cos(3 * t)
    return (radius * math.cos(2 * t), radius * math.sin(2 * t), 0.72 * math.sin(3 * t))


def field_line(t, phase, radius, modulation):
    """Wind flux lines through the local normal plane of the closed centerline."""
    center = centerline(t, modulation)
    tangent = unit(subtract(centerline(t + .002, modulation), centerline(t - .002, modulation)))
    normal = unit(cross(tangent, (0, 0, 1)))
    binormal = cross(tangent, normal)
    twist = phase + 2 * t
    offset = add(scale(math.cos(twist), normal), scale(math.sin(twist), binormal))
    return add(center, scale(radius, offset))


def project(point):
    """Oblique projection with its depth retained for the filament shading."""
    x, y, z = point
    angle = .92
    horizontal = x * math.cos(angle) - y * math.sin(angle)
    forward = x * math.sin(angle) + y * math.cos(angle)
    return horizontal, forward * .32 - z * .65, forward * .78 + z * .28


def path_data(points):
    return 'M' + ' '.join(f'{x:.2f},{y:.2f}' for x, y, _ in points)


def render(days):
    # Contributions modulate the geometry and particle rate, without displaying a calendar.
    activity = sum(math.log1p(entry.count) for entry in days) / len(days)
    active_fraction = sum(entry.count > 0 for entry in days) / len(days)
    modulation = .075 * math.tanh(activity / 2)
    radius = .28 + .15 * active_fraction
    line_count = 20
    outer_count = 6
    sample_count = 300
    lines = []
    for index in range(line_count + outer_count):
        outer = index >= line_count
        phase = TAU * ((index - line_count) / outer_count if outer else index / line_count)
        tube_radius = radius + .24 if outer else radius
        points = [project(field_line(sample * TAU / sample_count, phase, tube_radius, modulation))
                  for sample in range(sample_count + 1)]
        lines.append(points)

    # Fit the full projected sculpture in a narrow, transparent strip.
    all_points = [point for line in lines for point in line]
    min_x, max_x = min(p[0] for p in all_points), max(p[0] for p in all_points)
    min_y, max_y = min(p[1] for p in all_points), max(p[1] for p in all_points)
    min_z, max_z = min(p[2] for p in all_points), max(p[2] for p in all_points)
    x_scale = 718 / (max_x - min_x)
    y_scale = 156 / (max_y - min_y)
    center_x, center_y = (min_x + max_x) / 2, (min_y + max_y) / 2
    paths = [[(WIDTH / 2 + (x - center_x) * x_scale,
               HEIGHT / 2 + (y - center_y) * y_scale, z)
              for x, y, z in line] for line in lines]

    svg = [f'''<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-labelledby="title description">
  <title id="title">Braided particle flow through a torus knot</title>
  <desc id="description">An animated, magnetic-field-inspired particle ribbon. Its shape and particle speed respond to public GitHub activity.</desc>
  <style>
    .filament {{ fill: none; stroke: #326d80; stroke-linecap: round; }}
    .front {{ stroke: #216b79; }}
    .outer {{ stroke: #597e9b; }}
    .particle {{ fill: #217b8b; }}
    .tracer {{ fill: none; stroke: #3192a0; stroke-linecap: round; stroke-width: 1.2; opacity: .8; stroke-dasharray: 7 993; animation: orbit linear infinite; }}
    @keyframes orbit {{ to {{ stroke-dashoffset: -1000; }} }}
    @media (prefers-color-scheme: dark) {{
      .filament {{ stroke: #86b4c4; }}
      .front {{ stroke: #a0d6d1; }}
      .outer {{ stroke: #7f9dbd; }}
      .particle {{ fill: #c3f8ed; }}
      .tracer {{ stroke: #a7eddf; }}
    }}
    @media (prefers-reduced-motion: reduce) {{ .motion {{ display: none; }} }}
  </style>''']

    # Sort short portions by depth so the overlapping filaments read as a 3-D sculpture.
    segments = []
    for index, points in enumerate(paths):
        outer = index >= line_count
        for offset in range(0, sample_count, 15):
            portion = points[offset:offset + 16]
            depth = sum(p[2] for p in portion) / len(portion)
            normalized = (depth - min_z) / (max_z - min_z)
            opacity = (.12 + .16 * normalized) if outer else (.23 + .40 * normalized)
            width = .5 if outer else .64 + .19 * normalized
            style = 'outer' if outer else 'front' if normalized > .5 else ''
            segments.append((depth, f'  <path class="filament {style}" d="{path_data(portion)}" stroke-width="{width:.2f}" opacity="{opacity:.3f}"/>'))
    svg.extend(element for _, element in sorted(segments))

    # A few point particles and longer traces drift along the closed flux lines.
    particle_count = 8 + round(active_fraction * 12)
    svg.append('  <defs>')
    for i in range(particle_count):
        index = i * line_count // particle_count
        svg.append(f'    <path id="orbit-{i}" pathLength="1000" d="{path_data(paths[index])}Z"/>')
    svg.append('  </defs>')
    svg.append('  <g class="motion">')
    for i in range(particle_count):
        duration = 15.5 - 4.0 * math.tanh(activity / 2) + (i % 5) * 1.06
        delay = -((i * 2.73) % duration)
        size = 1.35 + .35 * (i % 3 == 0)
        svg.append(f'    <circle class="particle" r="{size:.2f}" opacity=".94"><animateMotion dur="{duration:.2f}s" begin="{delay:.2f}s" repeatCount="indefinite"><mpath href="#orbit-{i}"/></animateMotion></circle>')
        if i % 3 == 0:
            svg.append(f'    <use href="#orbit-{i}" class="tracer" style="animation-duration:{duration:.2f}s;animation-delay:{delay:.2f}s"/>')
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
