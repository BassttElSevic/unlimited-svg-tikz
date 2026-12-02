"""Affine geometry and the SVG viewport, in CSS pixels (96 px per inch)."""

import math
import re

NUMBER = r"[+-]?(?:\d*\.\d+|\d+\.?\d*)(?:[eE][+-]?\d+)?"
IDENTITY = (1., 0., 0., 1., 0., 0.)
UNITS = {"": 1., "px": 1., "in": 96., "cm": 96/2.54, "mm": 96/25.4,
         "q": 96/101.6, "pt": 96/72, "pc": 16.}


class UnsupportedSVG(ValueError):
    """The SVG cannot be rendered faithfully by the native TikZ backend."""


def finite(value):
    value = float(value)
    if not math.isfinite(value):
        raise UnsupportedSVG("Expected a finite number")
    return value


def fmt(value):
    finite(value)
    return f"{value:.9f}".rstrip("0").rstrip(".") if abs(value) >= 5e-10 else "0"


def numbers(value):
    if not value.strip():
        return []
    if not re.fullmatch(rf"\s*{NUMBER}(?:(?:\s*,\s*|\s+){NUMBER})*\s*", value):
        raise UnsupportedSVG(f"Invalid SVG number list: {value!r}")
    return [finite(token) for token in re.findall(NUMBER, value)]


def length(value, reference=None):
    m = re.fullmatch(rf"({NUMBER})([A-Za-z]*|%)", str(value).strip())
    if not m:
        raise UnsupportedSVG(f"Unsupported length: {value!r}")
    number, unit = finite(m[1]), m[2].lower()
    if unit == "%" and reference is not None:
        return number * reference / 100
    if unit not in UNITS:
        raise UnsupportedSVG(f"Unsupported length or missing viewport for {value!r}")
    return number * UNITS[unit]


def compose(left, right):
    a, b, c, d, e, f = left
    g, h, i, j, k, l = right
    return (a*g+c*h, b*g+d*h, a*i+c*j, b*i+d*j, a*k+c*l+e, b*k+d*l+f)


def translate(x, y):
    return (1., 0., 0., 1., x, y)


def transform(value):
    if not value or value.strip() == "none":
        return IDENTITY
    result = IDENTITY
    end = 0
    for m in re.finditer(r"([A-Za-z]+)\s*\(([^()]*)\)", value):
        if value[end:m.start()].strip(" \t\r\n,"):
            raise UnsupportedSVG(f"Invalid transform: {value!r}")
        name, ns = m[1], numbers(m[2])
        if name == "matrix" and len(ns) == 6:
            matrix = tuple(ns)
        elif name == "translate" and len(ns) in (1, 2):
            matrix = translate(ns[0], ns[1] if len(ns) == 2 else 0.)
        elif name == "scale" and len(ns) in (1, 2):
            matrix = (ns[0], 0., 0., ns[-1], 0., 0.)
        elif name == "rotate" and len(ns) in (1, 3):
            angle = math.radians(ns[0])
            a, b = math.cos(angle), math.sin(angle)
            matrix = (a, b, -b, a, 0., 0.)
            if len(ns) == 3:
                x, y = ns[1:]
                matrix = compose(translate(x, y), compose(matrix, translate(-x, -y)))
        elif name in ("skewX", "skewY") and len(ns) == 1:
            k = math.tan(math.radians(ns[0]))
            matrix = (1., 0., k, 1., 0., 0.) if name == "skewX" else (1., k, 0., 1., 0., 0.)
        else:
            raise UnsupportedSVG(f"Unsupported transform: {m[0]}")
        result = compose(result, matrix)
        end = m.end()
    if end == 0 or value[end:].strip():
        raise UnsupportedSVG(f"Invalid transform: {value!r}")
    return result


def cm(matrix):
    # TikZ's xy basis already maps SVG y downward. Conjugate the linear
    # part by the y reflection; the translation uses TikZ xy coordinates.
    a, b, c, d, e, f = map(fmt, matrix)
    return "cm={" + ",".join((a, fmt(-float(b)), fmt(-float(c)), d, f"({e},{f})")) + "}"


def viewport(root):
    vb = numbers(root.get("viewBox", ""))
    if vb and (len(vb) != 4 or min(vb[2:]) <= 0):
        raise UnsupportedSVG("Expected a positive viewBox width and height")
    # Standalone embedding convention: a missing dimension follows viewBox
    # aspect ratio. With neither viewBox nor dimensions, use 300 x 150.
    w_attr, h_attr = root.get("width"), root.get("height")
    w = length(w_attr) if w_attr and w_attr != "auto" else None
    h = length(h_attr) if h_attr and h_attr != "auto" else None
    if vb:
        vx, vy, vw, vh = vb
        if w is None:
            w = h * vw / vh if h is not None else vw
        if h is None:
            h = w * vh / vw
    else:
        w = 300. if w is None else w
        h = 150. if h is None else h
    if min(w, h) <= 0 or max(w, h) >= 21760:
        raise UnsupportedSVG("Canvas dimensions must be positive and fit TeX's dimension range")
    if not vb:
        return (w, h), (w, h), IDENTITY
    sx, sy = w/vw, h/vh
    parts = root.get("preserveAspectRatio", "xMidYMid meet").split()
    if parts[:1] == ["defer"]:
        parts = parts[1:]
    if not parts or len(parts) > 2 or (len(parts) == 2 and parts[1] not in ("meet", "slice")):
        raise UnsupportedSVG("Invalid preserveAspectRatio")
    align = parts[0]
    dx, dy = 0., 0.
    if align != "none":
        m = re.fullmatch(r"x(Min|Mid|Max)Y(Min|Mid|Max)", align)
        if not m:
            raise UnsupportedSVG("Invalid preserveAspectRatio alignment")
        sx = sy = (max if parts[1:] == ["slice"] else min)(sx, sy)
        fractions = {"Min": 0., "Mid": .5, "Max": 1.}
        dx, dy = (w-vw*sx)*fractions[m[1]], (h-vh*sy)*fractions[m[2]]
    return (w, h), (vw, vh), (sx, 0., 0., sy, dx-vx*sx, dy-vy*sy)
