import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from unlimited_svg_tikz.cli import main
from unlimited_svg_tikz.pipeline import convert_auto


class PipelineTests(unittest.TestCase):
    def test_text_uses_available_outline_route(self):
        with patch("unlimited_svg_tikz.pipeline.shutil.which", return_value="rsvg-convert"), \
             patch("unlimited_svg_tikz.pipeline.normalize_with_rsvg",
                   return_value='<svg><path d="M0 0h4v3z"/></svg>') as outline:
            tex, route = convert_auto("<svg><text>ABC</text></svg>")
        self.assertEqual(route, "rsvg")
        self.assertIn(r"\path[fill=", tex)
        outline.assert_called_once()

    def test_unavailable_normalizers_allow_native_text(self):
        with patch("unlimited_svg_tikz.pipeline.shutil.which", return_value=None):
            tex, route = convert_auto("<svg><text>ABC</text></svg>")
        self.assertEqual(route, "native")
        self.assertIn("ABC", tex)

    def test_svg_failure_preserves_existing_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src, dst = root / "input.svg", root / "out.tex"
            src.write_text("<broken>")
            dst.write_text("previous")
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(["svg", str(src), "-o", str(dst)]), 1)
            self.assertEqual(dst.read_text(), "previous")

    def test_official_file_contract_in_isolated_working_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "image.png"
            image.touch()
            svg = '<svg width="20" height="10"><rect width="20" height="10"/></svg>'
            (root / "infer_hf.py").write_text(
                "import sys\nfrom pathlib import Path\n"
                "assert Path(sys.argv[1]).is_file()\n"
                f"Path('output.svg').write_text({svg!r})\n"
            )
            tex, saved = root / "out.tex", root / "kept.svg"
            self.assertEqual(main(["image", str(image), "--upstream", str(root),
                                   "--python", sys.executable, "--save-svg", str(saved),
                                   "-o", str(tex)]), 0)
            self.assertEqual(saved.read_text(), svg)
            self.assertIn(r"\begin{tikzpicture}", tex.read_text())
            self.assertFalse((root / "output.svg").exists())

    def test_intermediate_survives_unsupported_svg(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            svg = '<svg><foreignObject/></svg>'
            with patch("unlimited_svg_tikz.cli.infer_image", return_value=svg):
                with contextlib.redirect_stderr(io.StringIO()):
                    result = main(["image", "x.png", "-o", str(root / "out.tex"),
                                   "--save-svg", str(root / "out.svg")])
            self.assertEqual(result, 1)
            self.assertEqual((root / "out.svg").read_text(), svg)
            self.assertFalse((root / "out.tex").exists())
