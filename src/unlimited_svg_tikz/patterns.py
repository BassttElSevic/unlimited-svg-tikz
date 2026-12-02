"""Expand normalized user-space pattern fills into clipped vector tiles."""

from copy import deepcopy
import math
import re
from xml.etree import ElementTree as ET

from .coordinates import UnsupportedSVG, fmt, transform
from .geometry import tikz_path

NS = "{http://www.w3.org/2000/svg}"


def expand_normalized_patterns(svg: str) -> str:
    """Only used on usvg output, where paths and paint coordinates are explicit."""
    root = ET.fromstring(svg)
    patterns = {p.get("id"): p for p in root.iter(NS + "pattern")}
    if not patterns:
        return svg
    definitions = root.find(NS + "defs")
    if definitions is None:
        return svg
    ids = {element.get("id") for element in root.iter()}
    serial = 0

    def identifier():
        nonlocal serial
        while True:
            serial += 1
            ident = f"svgTile{serial}"
            if ident not in ids:
                ids.add(ident)
                return ident

    tiles = {}
    count = 0

    def expand(path, pattern):
        nonlocal count
        if pattern.get("patternUnits") != "userSpaceOnUse" or pattern.get("viewBox"):
            raise UnsupportedSVG("Pattern units were not resolved to user space")
        w, h = (float(pattern.get(k)) for k in ("width", "height"))
        if min(w, h) <= 0:
            raise UnsupportedSVG("Expected positive pattern dimensions")
        x, y = (float(pattern.get(k, "0")) for k in ("x", "y"))
        matrix = pattern.get("patternTransform", "")
        a, b, c, d, e, f = transform(matrix)
        det = a*d - b*c
        if det == 0:
            raise UnsupportedSVG("Singular pattern transform")
        # Bezier control hulls conservatively bound the path in tile space.
        hull = [(float(u)-e, float(v)-f) for u,v in
                re.findall(r"\(([-.\d]+),([-.\d]+)\)", tikz_path(path))]
        group = ET.Element(NS + "g")
        if not hull:
            return group
        us = [((d*u-c*v)/det-x)/w for u,v in hull]
        vs = [((a*v-b*u)/det-y)/h for u,v in hull]
        cols = range(math.floor(min(us)), math.ceil(max(us)))
        rows = range(math.floor(min(vs)), math.ceil(max(vs)))
        count += len(cols)*len(rows)
        if count > 8192:
            raise UnsupportedSVG("Pattern would require over 8192 vector tiles")
        if pattern.get("id") not in tiles:
            clip_id, tile_id = identifier(), identifier()
            cut = ET.SubElement(definitions, NS + "clipPath", id=clip_id)
            ET.SubElement(cut, NS + "rect", width=fmt(w), height=fmt(h))
            tile = ET.SubElement(definitions, NS + "g", {"id": tile_id, "clip-path": f"url(#{clip_id})"})
            for child in pattern:
                if not child.get("id"):
                    child.set("id", identifier())
                ET.SubElement(tile, NS + "use", href="#" + child.get("id"))
            tiles[pattern.get("id")] = tile_id
        for key in ("transform", "opacity", "clip-path", "filter", "mask", "id"):
            if key in path.attrib:
                group.set(key, path.get(key))
        if path.get("paint-order", "normal") != "normal":
            raise UnsupportedSVG("Unsupported paint order on a pattern-filled path")
        cut_id = identifier()
        cut = ET.SubElement(definitions, NS + "clipPath", id=cut_id)
        ET.SubElement(cut, NS + "path", {"d": path.get("d"), "clip-rule": path.get("fill-rule", "nonzero")})
        filled = ET.SubElement(group, NS + "g", {"clip-path": f"url(#{cut_id})"})
        if path.get("fill-opacity"):
            filled.set("opacity", path.get("fill-opacity"))
        tiled = ET.SubElement(filled, NS + "g", {"transform": matrix} if matrix else {})
        for j in rows:
            for i in cols:
                ET.SubElement(tiled, NS + "use", {"href": "#" + tiles[pattern.get("id")],
                                                  "x": fmt(x+i*w), "y": fmt(y+j*h)})
        if path.get("stroke", "none") != "none":
            outline = deepcopy(path)
            for key in group.attrib:
                outline.attrib.pop(key, None)
            outline.set("fill", "none")
            group.append(outline)
        return group

    def visit(parent):
        for i, child in enumerate(list(parent)):
            if child.tag == NS + "defs":
                continue
            fill = re.fullmatch(r"url\(#([^)]+)\)", child.get("fill", ""))
            if child.tag == NS + "path" and fill and fill[1] in patterns:
                parent[i] = expand(child, patterns[fill[1]])
            else:
                visit(child)

    visit(root)
    return ET.tostring(root, encoding="unicode")
