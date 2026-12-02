"""Convert a supported standalone SVG into a self-contained editable TikZ picture."""

import math
import re
import textwrap
import xml.etree.ElementTree as ET

from .coordinates import (
    IDENTITY, UnsupportedSVG, cm, compose, fmt, length, transform, translate, viewport,
)
from .geometry import tikz_path
from .styles import (
    DEFAULTS, IGNORED, choice, opacity, paint, paint_options, style_for, stylesheet,
)

SVG_NS = "http://www.w3.org/2000/svg"
XLINK = "{http://www.w3.org/1999/xlink}href"
XML = "{http://www.w3.org/XML/1998/namespace}"
SHAPES = {
    "path": {"d"}, "rect": {"x","y","width","height","rx","ry"},
    "circle": {"cx","cy","r"}, "ellipse": {"cx","cy","rx","ry"},
    "line": {"x1","y1","x2","y2"}, "polyline": {"points"}, "polygon": {"points"},
}
ATTRS = {
    **SHAPES, "svg": {"version","baseProfile","x","y","width","height","viewBox","preserveAspectRatio"},
    "g": set(), "a": {"href",XLINK,"target"}, "use": {"href",XLINK,"x","y"},
    "text": {"x","y","dx","dy"}, "clipPath": {"clipPathUnits"},
}
GENERIC = {*DEFAULTS, *IGNORED, "class", "id", "style", "role", "tabindex", "focusable",
           XML+"lang", XML+"space", "lang"}
NON_RENDERED = {"title","desc","metadata","defs","style","clipPath","symbol",
                "linearGradient","radialGradient","pattern","mask","marker","filter"}


def tag(el):
    if el.tag.startswith("{"+SVG_NS+"}"):
        return el.tag.split("}", 1)[1]
    return el.tag


def validate(el):
    typ = tag(el)
    if typ not in ATTRS:
        raise UnsupportedSVG(f"Unsupported SVG element: <{typ}>")
    for attr in el.attrib:
        if attr in GENERIC or attr in ATTRS[typ] or attr.startswith(("data-","aria-")):
            continue
        # Editor metadata (e.g. Inkscape labels) is not a presentation property.
        if attr.startswith("{") and not attr.startswith((XML, "{"+SVG_NS+"}")):
            continue
        raise UnsupportedSVG(f"Unsupported attribute on <{typ}>: {attr}")


def reference(value):
    m = re.fullmatch(r"""url\(\s*(['"]?)#([^'"()\s]+)\1\s*\)""", value)
    if not m:
        raise UnsupportedSVG(f"Expected local URL reference, got {value!r}")
    return m[2]


def escape_tex(text):
    escapes = {"\\":r"\textbackslash{}", "{":r"\{", "}":r"\}", "$":r"\$", "&":r"\&",
               "#":r"\#", "_":r"\_", "%":r"\%", "~":r"\textasciitilde{}",
               "^":r"\textasciicircum{}", "<":r"\textless{}", ">":r"\textgreater{}",
               "|":r"\textbar{}"}
    return "".join(escapes.get(c,c) for c in text)


class _Renderer:
    def __init__(self, root):
        self.root = root
        self.canvas, self.user_size, self.view_matrix = viewport(root)
        self.extent = math.hypot(*self.user_size) / math.sqrt(2)
        self.ids = {}
        self.duplicate_ids = set()
        self.rules = []
        self.colors = {}
        self._style_cache = {}
        self.lines = []
        self.depth = 0
        for el in root.iter():
            if "id" in el.attrib:
                ident = el.attrib["id"]
                if ident in self.ids:
                    self.duplicate_ids.add(ident)
                self.ids[ident] = el
            if tag(el) == "style":
                if el.get("type","text/css") != "text/css" or el.get("media","all") != "all":
                    raise UnsupportedSVG("Only unconditional CSS stylesheets are supported")
                self.rules.extend(stylesheet(el.text or ""))
        self.rules.sort(key=lambda r:r[0])
        self.rendered = 0

    def emit(self, line):
        indent = "  " * self.depth
        if len(line) > 140 and line.startswith((r"\path[", r"\clip ", r"\fill[")):
            # Outlined text often produces megabyte-sized compound paths.
            # Split at existing whitespace to leave all TikZ tokens and the
            # single fill operation intact while respecting TeX line buffers.
            chunks = textwrap.wrap(line, width=120, break_long_words=False, break_on_hyphens=False)
            self.lines.append(indent + chunks[0])
            self.lines.extend(indent + "  " + chunk for chunk in chunks[1:])
        else:
            self.lines.append(indent + line)

    def scope(self, options=""):
        self.emit(r"\begin{scope}"+("["+options+"]" if options else ""))
        self.depth += 1

    def close(self):
        self.depth -= 1
        self.emit(r"\end{scope}")

    def palette(self, rgb):
        return self.colors.setdefault(rgb, "svgcolor"+rgb)

    def resolve(self, ident):
        if ident in self.duplicate_ids:
            raise UnsupportedSVG(f"Ambiguous duplicate element ID: {ident!r}")
        if ident not in self.ids:
            raise UnsupportedSVG(f"Unknown local fragment: #{ident}")
        return self.ids[ident]

    def frame(self):
        w, h = self.canvas
        return f"(0,0) rectangle ({fmt(w)},{fmt(h)})"

    def clip(self, value, matrix):
        cp = self.resolve(reference(value))
        if tag(cp) != "clipPath" or cp.get("clipPathUnits","userSpaceOnUse") != "userSpaceOnUse":
            raise UnsupportedSVG("Only userSpaceOnUse clipPath is supported")
        validate(cp)
        children = [child for child in cp if tag(child) not in NON_RENDERED]
        if len(children) != 1 or tag(children[0]) not in SHAPES:
            raise UnsupportedSVG("A clipPath must contain one shape (possibly a compound path)")
        el = children[0]
        validate(el)
        cp_style = self.definition_style(cp)
        style = style_for(el, tag(el), cp_style, self.rules)
        if style["clip-path"] != "none" or cp_style["clip-path"] != "none":
            raise UnsupportedSVG("Nested clipPath definitions are unsupported")
        clip_matrix = compose(matrix, compose(transform(cp_style["transform"]),transform(style["transform"])))
        winding = choice("clip-rule", style, {"evenodd":"even odd rule", "nonzero":"nonzero rule"})
        path = tikz_path(el, viewport=self.user_size)
        if not path or "none" in (cp_style["display"], style["display"]) or style["visibility"] != "visible":
            path = "(0,0) rectangle (0,0)"
        if winding == "even odd rule":
            self.emit(r"\pgfseteorule")
        self.emit(r"\clip {["+cm(clip_matrix)+"] "+path+"};")
        if winding == "even odd rule":
            self.emit(r"\pgfsetnonzerorule")

    def definition_style(self, el):
        if el in self._style_cache:
            return self._style_cache[el]
        if not hasattr(self, "_parents"):
            self._parents = {child: parent for parent in self.root.iter() for child in parent}
        ancestors = []
        while el is not None and el not in self._style_cache:
            ancestors.append(el)
            el = self._parents.get(el)
        style = self._style_cache.get(el, DEFAULTS)
        for ancestor in reversed(ancestors):
            style = style_for(ancestor, tag(ancestor), style, self.rules)
            self._style_cache[ancestor] = style
        return style

    def text(self, el, style):
        if len(el) or style["stroke"] != "none":
            raise UnsupportedSVG("Text outlines required for tspans or stroked text")
        content = " ".join((el.text or "").split())
        if not content:
            return
        if not content.isascii() or style.get("xml:space") == "preserve":
            raise UnsupportedSVG("Text outlines required for Unicode or preserved whitespace")
        rgb, alpha = paint(style["fill"], style["color"])
        if rgb is None:
            return
        family = style["font-family"].split(",")[0].strip(" '\"").lower()
        families = {"serif":r"\rmfamily", "sans-serif":r"\sffamily", "monospace":r"\ttfamily"}
        if family not in families:
            raise UnsupportedSVG(f"Use text outlines for exact font {family!r}")
        weight = choice("font-weight", style, {"bold":r"\bfseries","700":r"\bfseries","normal":"","400":""})
        face = choice("font-style", style, {"normal":"","italic":r"\itshape","oblique":r"\slshape"})
        size = length(style["font-size"])
        if size <= 0:
            return
        anchor = choice("text-anchor", style, {"start":"base west", "middle":"base", "end":"base east"})
        x = sum(length(el.get(k,"0"),self.user_size[0]) for k in ("x","dx"))
        y = sum(length(el.get(k,"0"),self.user_size[1]) for k in ("y","dy"))
        alpha *= opacity(style["fill-opacity"])
        font = families[family]+weight+face+r"\fontsize{"+fmt(size*.75)+"bp}{"+fmt(size*.9)+r"bp}\selectfont"
        self.emit(r"\node[inner sep=0pt,outer sep=0pt,anchor="+anchor+",text="+self.palette(rgb)
                  +",text opacity="+fmt(alpha)+",font={"+font+"}] at ("+fmt(x)+","+fmt(y)+") {"
                  +escape_tex(content)+"};")

    def leaf(self, el, typ, style, matrix):
        non_scaling = style["vector-effect"] == "non-scaling-stroke"
        if not non_scaling and style["vector-effect"] != "none":
            raise UnsupportedSVG(f"Unsupported vector-effect: {style['vector-effect']}")
        if matrix != IDENTITY:
            self.scope(cm(matrix) if non_scaling and typ != "text" else "transform canvas={"+cm(matrix)+"}")
        if typ == "text":
            self.text(el, style)
        else:
            if any(tag(child) not in NON_RENDERED for child in el):
                raise UnsupportedSVG(f"Unsupported child inside <{typ}>")
            path = tikz_path(el, viewport=self.user_size)
            if path:
                if style["fill"].startswith("url("):
                    from .gradients import gradient_fill
                    definition = self.resolve(reference(style["fill"]))
                    gradient = gradient_fill(el, path, definition, self.ids, self.user_size,
                                             self.definition_style(definition)["color"],
                                             opacity(style["fill-opacity"]), fill_rule=style["fill-rule"],
                                             computed_style=self.definition_style)
                    for line in gradient.splitlines():
                        self.emit(line)
                    style = {**style,"fill":"none"}
                options = paint_options(style, self.extent, self.palette)
                if options:
                    self.emit(r"\path["+",".join(options)+"] "+path+";")
        if matrix != IDENTITY:
            self.close()

    def draw(self, el, inherited, parent, active=()):
        typ = tag(el)
        if typ in NON_RENDERED:
            return
        self.rendered += 1
        if self.rendered > 200000:
            raise UnsupportedSVG("SVG reference expansion exceeds 200000 rendered elements")
        validate(el)
        style = style_for(el, typ, inherited, self.rules)
        style["xml:space"] = el.get(XML+"space", inherited.get("xml:space", "default"))
        if style["display"] == "none":
            return
        visible = choice("visibility", style, {"visible":True,"hidden":False,"collapse":False})
        group_alpha = opacity(style["opacity"])
        if group_alpha == 0:
            return
        matrix = compose(parent, transform(style["transform"]))
        saved_size, saved_extent = self.user_size, self.extent
        viewport_clip = False
        if typ == "svg":
            if el is self.root:
                matrix = compose(matrix, self.view_matrix)
            else:
                x = length(el.get("x","0"), self.user_size[0])
                y = length(el.get("y","0"), self.user_size[1])
                w = length(el.get("width","100%"), self.user_size[0])
                h = length(el.get("height","100%"), self.user_size[1])
                if min(w,h) <= 0:
                    return
                bounds = ET.Element("svg", {**el.attrib,"width":fmt(w),"height":fmt(h)})
                _, local_size, local_map = viewport(bounds)
                matrix = compose(matrix, translate(x,y))
                if style["overflow"] != "visible":
                    self.scope()
                    viewport_clip = True
                    self.emit(r"\clip {["+cm(matrix)+f"] (0,0) rectangle ({fmt(w)},{fmt(h)})"+"};")
                matrix = compose(matrix, local_map)
                self.user_size, self.extent = local_size, math.hypot(*local_size)/math.sqrt(2)
        if typ == "use":
            x = length(el.get("x","0"), self.user_size[0])
            y = length(el.get("y","0"), self.user_size[1])
            matrix = compose(matrix, translate(x,y))
        a,b,c,d,_,_ = matrix
        if a*d-b*c == 0:
            if viewport_clip:
                self.close()
            self.user_size, self.extent = saved_size, saved_extent
            return
        scoped = style["clip-path"] != "none" or group_alpha < 1
        if scoped:
            self.scope(f"opacity={fmt(group_alpha)},transparency group" if group_alpha < 1 else "")
            if group_alpha < 1:
                # Canvas-transformed children cannot contribute reliable PGF bounds.
                # Supply the SVG viewport explicitly as the transparency form bounds.
                self.emit(r"\path[use as bounding box] "+self.frame()+";")
            if style["clip-path"] != "none":
                self.clip(style["clip-path"], matrix)
        if typ in ("svg","g","a"):
            for child in el:
                self.draw(child, style, matrix, active)
        elif typ == "use":
            href = el.get("href", el.get(XLINK,""))
            if not href.startswith("#") or href in active:
                raise UnsupportedSVG(f"External or cyclic <use> reference: {href!r}")
            target = self.resolve(href[1:])
            if tag(target) in NON_RENDERED:
                raise UnsupportedSVG(f"Unsupported <use> target: {tag(target)}")
            self.draw(target, style, matrix, (*active, href))
        elif visible:
            self.leaf(el, typ, style, matrix)
        if scoped:
            self.close()
        if viewport_clip:
            self.close()
        self.user_size, self.extent = saved_size, saved_extent

    def document(self):
        self.draw(self.root, DEFAULTS, IDENTITY)
        return "\n".join([
            r"\documentclass[tikz,border=0pt]{standalone}",
            *[r"\definecolor{"+name+"}{HTML}{"+rgb+"}" for rgb,name in self.colors.items()],
            r"\begin{document}",r"\begin{tikzpicture}[x=0.75bp,y=-0.75bp]",
            r"\path[use as bounding box] "+self.frame()+";",
            r"\begin{scope}",r"\clip "+self.frame()+";",*self.lines,r"\end{scope}",
            r"\end{tikzpicture}",r"\end{document}", "",
        ])


def convert_svg(svg: str) -> str:
    """Return standalone TikZ. Unsupported visual features raise UnsupportedSVG.

    Pure XML input only. Text with generic font families uses a LaTeX
    font substitution. Convert text to paths first for exact typography.
    """
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b|<\?(?!xml\s)", svg, re.I):
        raise UnsupportedSVG("DOCTYPE, entity declarations and processing instructions are unsupported")
    try:
        root = ET.fromstring(svg)
    except ET.ParseError as e:
        raise ValueError(f"Invalid SVG XML: {e}") from e
    if tag(root) != "svg":
        raise UnsupportedSVG("Expected an SVG root element")
    try:
        return _Renderer(root).document()
    except RecursionError as e:
        raise UnsupportedSVG("SVG nesting depth exceeds the renderer limit") from e
