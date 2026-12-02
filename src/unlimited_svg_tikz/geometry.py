"""Translate SVG path data and basic shapes into an unpainted TikZ path.

Coordinates are absolute, in the element's **local**, y-down user space.
Callers supply the TikZ coordinate system, transforms, painting and clipping.
"""

from __future__ import annotations

import math
import re
from xml.etree.ElementTree import Element


_NUM = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
_NUMBER = re.compile(_NUM)
_LENGTH = re.compile(f"({_NUM})([a-zA-Z%]*)")
_SCALE = {"": 1, "px": 1, "in": 96, "cm": 96 / 2.54, "mm": 96 / 25.4,
          "q": 96 / 101.6, "pt": 96 / 72, "pc": 16}
_COMMANDS = "MmLlHhVvCcSsQqTtAaZz"


def _finite(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"Nonfinite SVG number: {value}")
    return number


def _fmt(value: float) -> str:
    if not math.isfinite(value):
        raise ValueError("SVG coordinates exceed the supported numeric range")
    number = f"{value:.9f}".rstrip("0").rstrip(".")
    return "0" if number == "-0" else number


def _point(z: complex) -> str:
    return f"({_fmt(z.real)},{_fmt(z.imag)})"


def _cubic(first: complex, second: complex, end: complex) -> str:
    return f".. controls {_point(first)} and {_point(second)} .. {_point(end)}"


class _Scanner:
    """Read parameters in context: e.g. the two flags in 'A5 5 0 0110 0'."""

    def __init__(self, data: str):
        self.data = data
        self.index = 0

    def peek(self) -> str:
        while self.index < len(self.data) and self.data[self.index] in " ,\n\t\r":
            self.index += 1
        return self.data[self.index:self.index + 1]

    def number(self) -> float:
        self.peek()
        match = _NUMBER.match(self.data, self.index)
        if not match:
            raise ValueError(f"Expected an SVG number near {self.data[self.index:self.index + 16]!r}")
        self.index = match.end()
        return _finite(match.group())

    def flag(self) -> bool:
        value = self.peek()
        if value not in ("0", "1"):
            raise ValueError("An SVG arc flag must be 0 or 1")
        self.index += 1
        return value == "1"

    def pair(self) -> complex:
        return complex(self.number(), self.number())


def _arc(start: complex, end: complex, rx: float, ry: float, rotation: float,
         large: bool, sweep: bool) -> list[str]:
    """W3C endpoint-to-center conversion, followed by tangent-matched cubics."""
    if start == end:
        return []
    if rx == 0 or ry == 0:
        return ["-- " + _point(end)]

    rx, ry = abs(rx), abs(ry)
    phi = math.radians(rotation % 360)
    axis = complex(math.cos(phi), math.sin(phi))
    local = (start - end) / (2 * axis)
    x, y = local.real / rx, local.imag / ry
    distance = math.hypot(x, y)
    if distance > 1:
        rx, ry = rx * distance, ry * distance
        x, y = x / distance, y / distance
        distance = 1
    # Unit-circle coordinates relative to the midpoint of the chord.
    offset = math.sqrt(max(0, (1 - distance) * (1 + distance)))
    if large == sweep:
        offset = -offset
    cx, cy = offset * (y / distance), offset * (-x / distance)
    theta = math.atan2(y - cy, x - cx)
    # asin of the half-chord avoids subtracting nearly equal endpoint angles.
    delta = 2 * math.asin(distance)
    if large:
        delta = math.tau - delta
    if not sweep:
        delta = -delta

    def ellipse(unit: complex) -> complex:
        return axis * complex(rx * unit.real, ry * unit.imag)

    pieces = max(1, math.ceil(abs(delta) / (math.pi / 4)))
    while True:
        step = delta / pieces
        k = 4 / 3 * math.tan(step / 4)
        # For a tangent-matched unit-circle cubic B(t) with cubic power
        # coefficient a, |B(t)|² - 1 = |a|²/4 * t²(1-t)²(2t-1)².
        # The product reaches 1/108. Scaling by the larger ellipse radius
        # bounds the local geometric error from radial projection.
        u = complex(math.cos(step), math.sin(step))
        a = 2 * (1 - u) + 3j * k * (1 + u)
        if max(rx, ry) * abs(a) ** 2 / 864 <= 0.001:
            break
        pieces *= 2
        if pieces > 4096:
            raise ValueError("SVG arc is too large for the requested geometric accuracy")

    initial = complex(math.cos(theta), math.sin(theta))
    result = []
    previous = start
    previous_unit = initial
    for index in range(1, pieces + 1):
        angle = index * step
        unit = complex(math.cos(theta + angle), math.sin(theta + angle))
        # Evaluate displacement from the known start rather than subtracting
        # the ellipse center from a point on a very large, nearly flat arc.
        displacement = initial * complex(-2 * math.sin(angle / 2) ** 2, math.sin(angle))
        current = end if index == pieces else start + ellipse(displacement)
        result.append(_cubic(previous + k * ellipse(1j * previous_unit),
                             current - k * ellipse(1j * unit), current))
        previous, previous_unit = current, unit
    return result


def _path(data: str) -> str:
    scan = _Scanner(data)
    parts = []
    current = subpath = last_control = 0j
    command = previous = ""
    has_segment = False
    while token := scan.peek():
        if token in _COMMANDS:
            command = token
            scan.index += 1
        if not command:
            raise ValueError("Expected an SVG path command")
        kind = command.upper()
        if not previous and kind != "M":
            raise ValueError("SVG paths must begin with moveto")
        if kind == "Z":
            parts.append("-- cycle")
            current = subpath
            previous, command = kind, ""
            continue
        if previous == "Z" and kind != "M":
            parts.append(_point(current))
        origin = current if command.islower() else 0j
        if kind == "M":
            current = subpath = origin + scan.pair()
            parts.append(_point(current))
            command = "l" if command.islower() else "L"
        elif kind in ("L", "H", "V"):
            if kind == "H":
                current = complex(origin.real + scan.number(), current.imag)
            elif kind == "V":
                current = complex(current.real, origin.imag + scan.number())
            else:
                current = origin + scan.pair()
            parts.append("-- " + _point(current))
        elif kind in ("C", "S"):
            if kind == "C":
                first = origin + scan.pair()
            else:
                first = 2 * current - last_control if previous in ("C", "S") else current
            last_control = origin + scan.pair()
            current = origin + scan.pair()
            parts.append(_cubic(first, last_control, current))
        elif kind in ("Q", "T"):
            if kind == "Q":
                last_control = origin + scan.pair()
            else:
                last_control = 2 * current - last_control if previous in ("Q", "T") else current
            end = origin + scan.pair()
            parts.append(_cubic(current + (last_control - current) * (2 / 3),
                                end + (last_control - end) * (2 / 3), end))
            current = end
        elif kind == "A":
            rx, ry, rotation = scan.number(), scan.number(), scan.number()
            large, sweep = scan.flag(), scan.flag()
            end = origin + scan.pair()
            parts.extend(_arc(current, end, rx, ry, rotation, large, sweep))
            current = end
        has_segment |= kind != "M"
        previous = kind
    return " ".join(parts) if has_segment else ""


def tikz_path(element: Element, viewport: tuple[float, float] | None = None) -> str:
    """Return a TikZ path body, or '' for empty geometry.

    Supports path, rect, circle, ellipse, line, polyline and polygon. viewport
    is the current viewport extent in local SVG units for percentage lengths.
    Raises ValueError for unsupported tags, unresolved lengths or malformed data.
    """
    tag = element.tag.rsplit("}", 1)[-1]

    def length(name: str, default: str = "0") -> float:
        raw = element.get(name, default).strip()
        match = _LENGTH.fullmatch(raw)
        if not match:
            raise ValueError(f"Unsupported SVG length for {name}: {raw!r}")
        magnitude, unit = _finite(match[1]), match[2].lower()
        if unit == "%" and viewport is not None:
            if name in ("x", "cx", "x1", "x2", "width", "rx"):
                base = viewport[0]
            elif name == "r":
                base = math.hypot(*viewport) / math.sqrt(2)
            else:
                base = viewport[1]
            return magnitude * (base / 100)
        if unit not in _SCALE:
            raise ValueError(f"Unresolved SVG length for {name}: {raw!r}")
        return magnitude * _SCALE[unit]

    def radii() -> tuple[float, float]:
        # SVG geometry properties resolve a missing, auto or negative radius
        # from the other axis's used value. Both auto resolve to zero.
        rx = length("rx") if element.get("rx", "auto").strip() != "auto" else -1
        ry = length("ry") if element.get("ry", "auto").strip() != "auto" else -1
        return (max(0, ry) if rx < 0 else rx,
                max(0, rx) if ry < 0 else ry)

    if tag == "path":
        return _path(element.get("d", ""))
    if tag == "line":
        start = complex(length("x1"), length("y1"))
        end = complex(length("x2"), length("y2"))
        return f"{_point(start)} -- {_point(end)}"
    if tag in ("polyline", "polygon"):
        scan = _Scanner(element.get("points", ""))
        points = []
        while scan.peek():
            points.append(_point(scan.pair()))
        if len(points) < 2:
            return ""
        return " -- ".join(points) + (" -- cycle" if tag == "polygon" else "")
    if tag in ("circle", "ellipse"):
        center = complex(length("cx"), length("cy"))
        if tag == "circle":
            rx = ry = length("r")
        else:
            rx, ry = radii()
        if min(rx, ry) <= 0:
            return ""
        start, opposite = center + rx, center - rx
        parts = [_point(start), *_arc(start, opposite, rx, ry, 0, False, True),
                 *_arc(opposite, start, rx, ry, 0, False, True), "-- cycle"]
        return " ".join(parts)
    if tag != "rect":
        raise ValueError(f"Unsupported geometry: {tag}")
    x, y = length("x"), length("y")
    if any(element.get(key, "auto").strip() == "auto" for key in ("width", "height")):
        return ""
    w, h = length("width"), length("height")
    if min(w, h) <= 0:
        return ""
    rx, ry = radii()
    rx, ry = min(rx, w / 2), min(ry, h / 2)
    if min(rx, ry) <= 0:
        points = (complex(x, y), complex(x + w, y), complex(x + w, y + h), complex(x, y + h))
        return " -- ".join(map(_point, points)) + " -- cycle"

    start = complex(x + rx, y)
    corners = [
        (complex(x + w - rx, y), complex(x + w, y + ry)),
        (complex(x + w, y + h - ry), complex(x + w - rx, y + h)),
        (complex(x + rx, y + h), complex(x, y + h - ry)),
        (complex(x, y + ry), start),
    ]
    parts = [_point(start)]
    for first, end in corners:
        parts.append("-- " + _point(first))
        parts.extend(_arc(first, end, rx, ry, 0, False, True))
    parts.append("-- cycle")
    return " ".join(parts)


path_d = tikz_path
