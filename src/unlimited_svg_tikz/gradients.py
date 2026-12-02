"""SVG paint servers expressed as clipped native PGF axial and radial shadings."""

import hashlib
import math
import re

from .coordinates import IDENTITY, UnsupportedSVG, compose, fmt, length, transform
from .styles import opacity as css_opacity, paint


def _tag(element):
    return element.tag.rsplit("}", 1)[-1]


def _bounds(path):
    """Tight (un-stroked) bounding box of normalized local TikZ geometry."""
    extrema = []
    points = re.finditer(r"\(([-.\d]+),([-.\d]+)\)", path)
    end = 0
    previous = 0j
    for match in points:
        point = complex(float(match[1]), float(match[2]))
        if "controls" in path[end:match.start()]:
            p1 = point
            second = next(points)
            p2 = complex(float(second[1]), float(second[2]))
            match = next(points)
            point = complex(float(match[1]), float(match[2]))
            a = point - 3*p2 + 3*p1 - previous
            b = 2*(previous - 2*p1 + p2)
            c = p1 - previous
            for A, B, C in ((a.real, b.real, c.real), (a.imag, b.imag, c.imag)):
                if abs(A) < 1e-14:
                    roots = [-C/B] if B else []
                else:
                    disc = B*B - 4*A*C
                    roots = [] if disc < 0 else [(-B + sign*math.sqrt(disc))/(2*A) for sign in (-1, 1)]
                for t in roots:
                    if 0 < t < 1:
                        extrema.append((1-t)**3*previous + 3*t*(1-t)**2*p1 +
                                       3*t*t*(1-t)*p2 + t**3*point)
        extrema.append(point)
        end, previous = match.end(), point
    xs = [z.real for z in extrema]
    ys = [z.imag for z in extrema]
    return min(xs), min(ys), max(xs), max(ys)


def _server(definition, ids, current, computed_style=None):
    attrs = {}
    stops = []
    seen = set()
    node = definition
    while True:
        if node in seen or _tag(node) not in ("linearGradient", "radialGradient"):
            raise UnsupportedSVG("Invalid or cyclic SVG gradient template")
        seen.add(node)
        attrs = {**node.attrib, **attrs}
        if not stops:
            stops = [child for child in node if _tag(child) == "stop"]
        href = node.get("href", node.get("{http://www.w3.org/1999/xlink}href"))
        if href is None:
            break
        if not href.startswith("#") or href[1:] not in ids:
            raise UnsupportedSVG("Gradient refers to an unavailable template")
        node = ids[href[1:]]
    if attrs.get("spreadMethod", "pad") != "pad":
        raise UnsupportedSVG("Only the pad gradient spread method is supported")
    if attrs.get("color-interpolation", "sRGB") not in ("sRGB", "auto"):
        raise UnsupportedSVG("Gradient requires a color space other than sRGB")
    colors = []
    for stop in stops:
        style = dict(stop.attrib)
        for declaration in stop.get("style", "").split(";"):
            if declaration.strip():
                key, value = declaration.split(":", 1)
                style[key.strip()] = value.strip()
        if computed_style is not None:
            style.update(computed_style(stop))
        elif "class" in style:
            raise UnsupportedSVG("Stylesheet selectors on gradient stops are unsupported")
        rgb, alpha = paint(style.get("stop-color", "black"), style.get("color", attrs.get("color", current)))
        if rgb is None:
            raise UnsupportedSVG("Invalid stop-color")
        alpha *= css_opacity(style.get("stop-opacity", "1"))
        offset = max(colors[-1][0] if colors else 0, min(1, length(style.get("offset", "0"), 1)))
        rgba = tuple(int(rgb[i:i+2], 16)/255 for i in (0, 2, 4)) + (alpha,)
        colors.append((offset, rgba))
    return attrs, colors


def _map(matrix, z, direction=False):
    a, b, c, d, e, f = matrix
    return complex(a*z.real + c*z.imag, b*z.real + d*z.imag) + (0j if direction else complex(e, f))


def _coordinates(matrix, box):
    a, b, c, d, e, f = matrix
    det = a*d - b*c
    if det == 0:
        raise UnsupportedSVG("Singular SVG gradient transformation")
    inverse = (d/det, -b/det, -c/det, a/det, (c*f-d*e)/det, (b*e-a*f)/det)
    x0, y0, x1, y1 = box
    return [_map(inverse, complex(x, y)) for x in (x0, x1) for y in (y0, y1)]


def _spec(stops, mask=False):
    """PGF positions live on a fixed-size reference cell in bp."""
    parts = []
    last = -1
    for position, rgba in stops:
        # PGF's PDF function stitching requires strictly increasing positions.
        # Refuse duplicate stops (hard edges) instead of introducing a ramp.
        if position <= last:
            raise UnsupportedSVG("Coincident gradient stops are unsupported")
        last = position
        rgb = (rgba[3],)*3 if mask else rgba[:3]
        components = ",".join(fmt(v) for v in rgb)
        parts.append(f"rgb({fmt(position)}bp)=({components})")
    return "; ".join(parts)


def gradient_fill(element, path, definition, ids, viewport, inherited_color="#000000",
                  opacity=1.0, fill_rule="nonzero", computed_style=None):
    """Emit a self-contained path fill inside the caller's local SVG coordinate system.

    Supports sRGB pad gradients, bounding-box and viewport units, affine gradient
    transforms and local gradient templates. Variable alpha uses a second native
    PGF shading as a PDF luminosity soft mask. The caller emits the stroke.
    """
    attrs, stops = _server(definition, ids, inherited_color, computed_style)
    if not stops or not path or opacity <= 0:
        return ""
    # Pad to both gradient endpoints, preserving each specified stop exactly.
    if stops[0][0] > 0:
        stops.insert(0, (0., stops[0][1]))
    if stops[-1][0] < 1:
        stops.append((1., stops[-1][1]))
    box = _bounds(path)
    x0, y0, x1, y1 = box
    if x0 == x1 or y0 == y1:
        return ""
    units = attrs.get("gradientUnits", "objectBoundingBox")
    if units == "objectBoundingBox":
        matrix = (x1-x0, 0, 0, y1-y0, x0, y0)
        w = h = 1.
    elif units == "userSpaceOnUse":
        matrix = IDENTITY
        w, h = viewport
    else:
        raise UnsupportedSVG(f"Invalid gradientUnits: {units}")
    matrix = compose(matrix, transform(attrs.get("gradientTransform", "")))
    corners = _coordinates(matrix, box)
    def pos(x, y, dx, dy):
        return complex(length(attrs.get(x, dx), w), length(attrs.get(y, dy), h))

    radial = _tag(definition) == "radialGradient"
    if radial:
        center = pos("cx", "cy", "50%", "50%")
        focus = pos("fx", "fy", attrs.get("cx", "50%"), attrs.get("cy", "50%"))
        radius = length(attrs.get("r", "50%"), math.hypot(w, h)/math.sqrt(2))
        if length(attrs.get("fr", "0"), math.hypot(w, h)/math.sqrt(2)) != 0:
            raise UnsupportedSVG("Radial gradients with nonzero focal radius are unsupported")
        if radius and abs(center-focus) >= radius:
            raise UnsupportedSVG("Radial gradient focus must be inside the end circle")
        if radius < 0:
            raise UnsupportedSVG("Negative gradient radius")
        span = radius
    else:
        start = pos("x1", "y1", "0%", "0%")
        vector = pos("x2", "y2", "100%", "0%") - start
        span = abs(vector)
    rule = "even odd rule" if fill_rule == "evenodd" else "nonzero rule"
    if not span:
        rgba = stops[-1][1]
        rgb = ",".join(fmt(v) for v in rgba[:3])
        return (r"\begin{scope}" + "\n" + rf"\definecolor{{svgflat}}{{rgb}}{{{rgb}}}" + "\n" +
                rf"\fill[svgflat,{rule},opacity={fmt(opacity*rgba[3])}] {path};" + "\n" + r"\end{scope}")

    if radial:
        # Extend the pencil of circles until every corner is contained. Beyond
        # t=1 the terminal stop color is constant, implementing SVG pad.
        cover = max(1., max(abs(z-focus) for z in corners)/(radius-abs(center-focus))) * 1.0001
        origin = focus + cover*(center-focus)
        unit = cover*radius/50
        vx, vy = complex(unit), -1j*unit
        inner = (focus-origin)/unit
        declare = r"\pgfdeclareradialshading"
        dimension = rf"\pgfpoint{{{fmt(inner.real)}bp}}{{{fmt(-inner.imag)}bp}}"
        spec = [(t*50/cover, color) for t, color in stops]
        spec.append((50., stops[-1][1]))
    else:
        projected = [(p-start)/vector for p in corners]
        lo = min(0., min(z.real for z in projected)) - 0.0001
        hi = max(1., max(z.real for z in projected)) + 0.0001
        bottom, top = min(z.imag for z in projected)-0.0001, max(z.imag for z in projected)+0.0001
        origin = start + vector * complex((lo+hi)/2, (bottom+top)/2)
        vx, vy = vector*(hi-lo)/100, -1j*vector*(top-bottom)/100
        declare, dimension = r"\pgfdeclarehorizontalshading", "100bp"
        spec = [(0., stops[0][1]), *[((t-lo)*100/(hi-lo), color) for t, color in stops],
                (100., stops[-1][1])]

    origin = _map(matrix, origin)
    vx, vy = _map(matrix, vx, True), _map(matrix, vy, True)
    rgba_spec = _spec(spec)
    # A content-derived identifier is safe to interpolate in TeX and gives
    # distinct painted objects their own shadings across multiple picture files.
    mask = _spec(spec, mask=True)
    ident = "svggrad" + hashlib.sha256((declare+dimension+rgba_spec+mask).encode()).hexdigest()[:16]
    alpha = {rgba[3] for _, rgba in spec}
    out = [r"\begin{scope}", r"\pgfseteorule" if fill_rule == "evenodd" else r"\pgfsetnonzerorule",
           rf"\clip {path};", r"\pgfsetnonzerorule",
           f"{declare}{{{ident}}}{{{dimension}}}{{{rgba_spec}}}"]
    if len(alpha) > 1:
        out.extend([f"{declare}{{{ident}alpha}}{{{dimension}}}{{{mask}}}",
                    rf"\pgfdeclarefading{{{ident}mask}}{{\pgfpicturefalse\pgfuseshading{{{ident}alpha}}}}"])
    else:
        opacity *= next(iter(alpha))
    # Shadings are measured in big points; the surrounding SVG basis uses
    # .75bp per CSS px and negates y. Transform the shading cell onto this basis.
    transform_args = "".join("{"+fmt(v)+"}" for v in
                             (.75*vx.real, -.75*vx.imag, .75*vy.real, -.75*vy.imag))
    out.extend([rf"\pgftransformcm{transform_args}{{\pgfpointxy{{{fmt(origin.real)}}}{{{fmt(origin.imag)}}}}}",
                r"\pgflowlevelsynccm"])
    if opacity != 1:
        out.append(rf"\pgfsetfillopacity{{{fmt(opacity)}}}")
    if len(alpha) > 1:
        out.append(rf"\pgfsetfading{{{ident}mask}}{{}}")
    out.extend([rf"\pgftext{{\pgfuseshading{{{ident}}}}}", r"\end{scope}"])
    return "\n".join(out)
