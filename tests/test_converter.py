"""Semantic checks that a pixel-level comparison can easily miss."""

import unittest

from unlimited_svg_tikz.converter import UnsupportedSVG, convert_svg
from unlimited_svg_tikz.coordinates import viewport
from xml.etree.ElementTree import fromstring


class NativeConverterTests(unittest.TestCase):
    def test_stylesheet_specificity_and_currentcolor(self):
        tex = convert_svg("""<svg width="30" height="20">
          <style>#color{fill:currentColor} .a {fill:green} path {fill:black}</style>
          <g color="rgb(128, 62, 241)"><path class="a" id="color" fill="blue"
             d="M0 0h20v20z"/></g>
          <circle r="2" cx="20" class="a" style="fill:#e6a"/>
          </svg>""")
        self.assertIn("{803EF1}", tex)
        self.assertIn("{EE66AA}", tex)
        self.assertNotIn("{008000}", tex)

    def test_aligned_viewbox_with_percent_geometry(self):
        canvas, basis, matrix = viewport(fromstring(
            '<svg width="200" height="80" viewBox="-20 0 100 80"/>'))
        self.assertEqual((200, 80), canvas)
        self.assertEqual((100, 80), basis)
        self.assertEqual((1, 0, 0, 1, 70, 0), matrix)

    def test_unknown_features_are_explicit(self):
        for svg in ['<svg><path filter="url(#blur)" d="M0 0l2 3"/></svg>',
                    '<svg><style>g > rect {fill:blue}</style></svg>',
                    '<svg><g id="loop"><use href="#loop"/></g></svg>',
                    '<svg><image href="photo.png"/></svg>']:
            with self.subTest(svg=svg), self.assertRaises(UnsupportedSVG):
                convert_svg(svg)

    def test_hidden_parent_child_can_override(self):
        tex = convert_svg("""<svg><g visibility="hidden" fill="red">
          <circle r="3"/>
          <circle r="2" visibility="visible" fill="blue"/>
        </g></svg>""")
        self.assertNotIn("{FF0000}", tex)
        self.assertIn("{0000FF}", tex)

    def test_escaped_text_never_interprets_tex(self):
        tex = convert_svg('<svg><text x="5" y="5">a_%#&amp;{b}</text></svg>')
        self.assertIn(r"a\_\%\#\&\{b\}", tex)

    def test_duplicate_ids_only_matter_when_referenced(self):
        content = '<circle id="a" r="3"/><rect id="a" width="3" height="3"/>'
        self.assertIn(r"\path[fill=", convert_svg("<svg>" + content + "</svg>"))
        with self.assertRaisesRegex(UnsupportedSVG, "duplicate"):
            convert_svg('<svg>' + content + '<use href="#a"/></svg>')

    def test_stops_resolve_color_and_selectors_at_definition(self):
        svg = """<svg color="blue" width="80" height="60">
          <style>stop.hot {stop-color:currentColor;color:lime}</style>
          <defs><linearGradient id="paint"><stop stop-color="currentColor"/>
            <stop class="hot" offset="1"/></linearGradient></defs>
          <rect fill="url(#paint)" color="red" width="60" height="30"/></svg>"""
        tex = convert_svg(svg)
        self.assertIn("=(0,0,1)", tex)
        self.assertIn("=(0,1,0)", tex)
        self.assertNotIn("=(1,0,0)", tex)

    def test_inherited_preserved_whitespace_requires_outlines(self):
        with self.assertRaisesRegex(UnsupportedSVG, "preserved whitespace"):
            convert_svg('<svg xml:space="preserve"><text>  hi  </text></svg>')


if __name__ == "__main__":
    unittest.main()
