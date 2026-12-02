"""A deliberately bounded SVG presentation-attribute and CSS cascade."""

import math
import re

from .colors import NAMED
from .coordinates import NUMBER, UnsupportedSVG, finite, fmt, length

INHERITED = {
    "fill": "black", "stroke": "none", "color": "black", "fill-rule": "nonzero",
    "fill-opacity": "1", "stroke-opacity": "1", "stroke-width": "1",
    "stroke-linecap": "butt", "stroke-linejoin": "miter", "stroke-miterlimit": "4",
    "stroke-dasharray": "none", "stroke-dashoffset": "0", "clip-rule": "nonzero",
    "visibility": "visible", "font-family": "serif", "font-style": "normal",
    "font-size": "16", "font-weight": "normal", "text-anchor": "start",
}
LOCAL = {"opacity": "1", "display": "inline", "clip-path": "none",
         "vector-effect": "none", "transform": "none", "overflow": "auto",
         "stop-color": "black", "stop-opacity": "1"}
DEFAULTS = {**INHERITED, **LOCAL}
# These settings do not change native geometry or paint.
IGNORED = {"pointer-events", "cursor", "color-rendering", "text-rendering", "shape-rendering"}
IDENT = r"[a-zA-Z_][\w-]*"


def declarations(text):
    result = {}
    for entry in text.split(";"):
        if not entry.strip():
            continue
        if ":" not in entry:
            raise UnsupportedSVG(f"Invalid style declaration: {entry!r}")
        prop, value = (x.strip() for x in entry.split(":", 1))
        prop = prop.lower()
        if prop in IGNORED:
            continue
        if prop not in DEFAULTS or "!important" in value.lower():
            raise UnsupportedSVG(f"Unsupported CSS declaration: {entry}")
        result[prop] = value
    return result


def stylesheet(text):
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    end = 0
    rules = []
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", text):
        if text[end:m.start()].strip():
            raise UnsupportedSVG("Unsupported nested CSS block")
        properties = declarations(m[2])
        for selector in m[1].split(","):
            selector = selector.strip()
            tok = re.fullmatch(rf"(\*|{IDENT})?((?:[.#]{IDENT})*)", selector)
            if not tok or not selector:
                raise UnsupportedSVG(f"Unsupported CSS selector: {selector!r}")
            parts = re.findall(rf"([.#])({IDENT})", tok[2])
            classes = [v for k,v in parts if k == "."]
            ids = [v for k,v in parts if k == "#"]
            rank = (len(ids), len(classes), int(tok[1] not in ("*", None)))
            rules.append((rank, tok[1], classes, ids, properties))
        end = m.end()
    if text[end:].strip():
        raise UnsupportedSVG("Unsupported CSS syntax")
    return rules


def style_for(el, tag, inherited, rules):
    props = {k:v for k,v in el.attrib.items() if k in DEFAULTS}
    classes = set(el.get("class", "").split())
    for rank, typ, needed, ids, declarations_ in rules:
        if typ in (None, "*", tag) and all(c in classes for c in needed) and all(i == el.get("id") for i in ids):
            props.update(declarations_)
    props.update(declarations(el.get("style", "")))
    computed = {**LOCAL, **{k: inherited.get(k, v) for k, v in INHERITED.items()}}
    for k, v in props.items():
        if v == "inherit" or (v == "unset" and k in INHERITED):
            computed[k] = inherited.get(k, DEFAULTS[k])
        elif v in ("initial", "unset"):
            computed[k] = DEFAULTS[k]
        else:
            computed[k] = v
    if computed["color"].lower() == "currentcolor":
        computed["color"] = inherited.get("color", "black")
    # Resolve relative font sizes once where specified, before inheritance.
    if "font-size" in props and computed["font-size"].endswith("%"):
        computed["font-size"] = fmt(length(computed["font-size"], length(inherited.get("font-size", "16"))))
    return computed


def opacity(value):
    n = length(value, 1.) if value.endswith("%") else finite(value)
    return max(0., min(1., n))


def paint(value, current):
    value = value.strip().lower()
    if value == "currentcolor":
        value = current.strip().lower()
    if value == "none":
        return None, 1.
    if value == "transparent":
        return "000000", 0.
    if value in NAMED:
        return NAMED[value].upper(), 1.
    if value.startswith("#"):
        digits = value[1:]
        if len(digits) in (3, 4):
            digits = "".join(c*2 for c in digits)
        if len(digits) not in (6, 8) or not re.fullmatch("[a-f0-9]+", digits):
            raise UnsupportedSVG(f"Invalid hex color: {value}")
        return digits[:6].upper(), int(digits[6:] or "ff", 16)/255
    m = re.fullmatch(r"rgba?\(([^()]+)\)", value)
    if m:
        fields = re.split(r"\s*,\s*|\s*/\s*|\s+", m[1].strip())
        if len(fields) in (3, 4) and all(re.fullmatch(rf"{NUMBER}%?", v) for v in fields):
            rgb = [length(v, 255.) for v in fields[:3]]
            return "".join(f"{max(0, min(255, math.floor(c+.5))):02X}" for c in rgb), opacity(fields[3]) if len(fields)==4 else 1.
    raise UnsupportedSVG(f"Unsupported paint: {value!r}")


def choice(key, style, choices):
    value = style[key]
    if value not in choices:
        raise UnsupportedSVG(f"Unsupported {key}: {value!r}")
    return choices[value]


def paint_options(style, extent, palette):
    result = []
    for prop, option in [("fill","fill"), ("stroke","draw")]:
        color, alpha = paint(style[prop], style["color"])
        if color is None:
            continue
        if prop == "stroke" and length(style["stroke-width"], extent) <= 0:
            continue
        result.append(f"{option}={palette(color)}")
        combined = alpha * opacity(style[prop+"-opacity"])
        if combined != 1.:
            result.append(f"{option} opacity={fmt(combined)}")
        if prop == "fill":
            rule = choice("fill-rule", style, {"nonzero":"nonzero rule", "evenodd":"even odd rule"})
            if rule != "nonzero rule":
                result.append(rule)
        else:
            width = length(style["stroke-width"], extent)
            cap = choice("stroke-linecap", style, {"butt":"butt","round":"round","square":"rect"})
            join = choice("stroke-linejoin", style, {"miter":"miter","bevel":"bevel","round":"round"})
            miter = finite(style["stroke-miterlimit"])
            if miter < 1:
                raise UnsupportedSVG("stroke-miterlimit must be at least 1")
            result.extend((f"line width={fmt(.75*width)}bp",f"line cap={cap}",f"line join={join}",f"miter limit={fmt(miter)}"))
            dash = style["stroke-dasharray"].strip()
            if dash != "none":
                ds = [length(tok, extent) for tok in re.split(r"[\s,]+", dash)]
                if min(ds) < 0:
                    raise UnsupportedSVG("Negative stroke dash length")
                if any(ds):
                    if len(ds) % 2:
                        ds *= 2
                    seq = " ".join(f"{'off' if i%2 else 'on'} {fmt(.75*v)}bp" for i,v in enumerate(ds))
                    result.append(f"dash pattern={seq}")
                    offset = length(style["stroke-dashoffset"], extent) % sum(ds)
                    result.append(f"dash phase={fmt(.75*offset)}bp")
    return result
