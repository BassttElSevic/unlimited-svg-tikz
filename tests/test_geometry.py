import math
import re
import unittest
from xml.etree.ElementTree import Element

from unlimited_svg_tikz.geometry import tikz_path


def path(d):
    return tikz_path(Element("path", {"d": d}))


class GeometryTests(unittest.TestCase):
    def test_subpaths_implicit_repeated_commands_and_exponents(self):
        self.assertEqual(path("m1e1,1 2,2h-1.5v.5z l-1-2"),
                         "(10,1) -- (12,3) -- (10.5,3) -- (10.5,3.5) -- cycle (10,1) -- (9,-1)")

    def test_quadratic_degree_elevation_and_smooth_reflection(self):
        self.assertEqual(path("M0 0 q3 6 6 0t6 0"),
                         "(0,0) .. controls (2,4) and (4,4) .. (6,0) "
                         ".. controls (8,-4) and (10,-4) .. (12,0)")

    def test_smooth_cubic_resets_after_line(self):
        self.assertIn("controls (4,0) and (5,-1) .. (6,0) -- (7,0) "
                      ".. controls (7,0) and (8,1)", path("M0 0 C1 1 2 0 3 0 S5 -1 6 0 H7 s1 1 2 0"))

    def test_compact_arc_flags_and_corrected_radii(self):
        self.assertEqual(path("M0 0 A1 1 0 0110 0"), path("M0 0 A5 5 0 0 1 10 0"))
        self.assertEqual(path("M0 0 A0 2 90 0 1 3 4"), "(0,0) -- (3,4)")

    def test_four_rotated_elliptical_arcs_against_analytic_ellipse(self):
        # Generated from a known tilted ellipse, so the reference is independent
        # of the endpoint-to-center conversion in the renderer.
        rx, ry = 1700, 420
        rotation = complex(math.cos(0.43), math.sin(0.43))
        def ellipse(t):
            return rotation * complex(rx * math.cos(t), ry * math.sin(t)) + (20 - 70j)

        for sweep in (0, 1):
            for large in (0, 1):
                angle = (5.12 if large else 1.16) * (1 if sweep else -1)
                start, end = ellipse(1), ellipse(1 + angle)
                result = path(f"M{start.real} {start.imag} A{rx} {ry} {math.degrees(.43)} "
                              f"{large} {sweep} {end.real} {end.imag}")
                points = [complex(float(x), float(y)) for x, y in re.findall(r"\(([^,]+),([^)]+)\)", result)]
                previous = points[0]
                for first, second, last in zip(points[1::3], points[2::3], points[3::3]):
                    for i in range(1, 16):
                        t = i / 16
                        z = ((1-t)**3*previous + 3*t*(1-t)**2*first
                             + 3*t*t*(1-t)*second + t**3*last)
                        local = (z - (20 - 70j)) / rotation
                        radius = math.hypot(local.real / rx, local.imag / ry)
                        self.assertLess(abs(radius - 1)*rx, 0.001001)
                    previous = last
                self.assertLess(abs(previous - end), 1e-8)

    def test_percentage_lengths_and_empty_shapes(self):
        rect = Element("rect", width="50%", height="2.54cm")
        self.assertEqual(tikz_path(rect, (300, 200)), "(0,0) -- (150,0) -- (150,96) -- (0,96) -- cycle")
        self.assertEqual(tikz_path(Element("circle", r="0")), "")
        self.assertEqual(path("M0 0"), "")
        with self.assertRaises(ValueError):
            tikz_path(rect)

    def test_rounded_rectangle_and_circle_closed(self):
        rounded = tikz_path(Element("rect", width="40", height="10", rx="20"))
        self.assertTrue(rounded.startswith("(20,0)"))
        self.assertIn("(40,5)", rounded)
        self.assertTrue(rounded.endswith("-- cycle"))
        self.assertTrue(tikz_path(Element("circle", r="25")).endswith("-- cycle"))

    def test_reject_incomplete_geometry(self):
        for d in ("M2", "M0 0 Q4 5", "M2 4z 3", "M0 0a5 5 90 2 1 4 5", "Z"):
            with self.subTest(d=d), self.assertRaises(ValueError):
                path(d)
