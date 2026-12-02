"""Adapters for the optional usvg preprocessor and official image predictor."""

from pathlib import Path
import os
import shutil
import subprocess
import tempfile
from xml.etree import ElementTree as ET

from .converter import convert_svg


def check_static_source(svg: str) -> None:
    """Reject inputs that a static vector preprocessor can silently discard."""
    root = ET.fromstring(svg)
    if root.tag.rsplit("}", 1)[-1] != "svg":
        raise ValueError("Expected an SVG root element")
    unsupported = {"image", "foreignObject", "video", "audio", "canvas", "script", "animate",
                   "animateMotion", "animateTransform", "set", "discard"}
    for node in root.iter():
        tag = node.tag.rsplit("}", 1)[-1]
        if tag in unsupported:
            raise ValueError(f"Static vector conversion cannot preserve <{tag}>")
        href = node.get("href", node.get("{http://www.w3.org/1999/xlink}href", ""))
        if tag != "a" and href and not href.startswith("#"):
            raise ValueError(f"External SVG resource is unsupported on <{tag}>")


def normalize_svg(svg: str, executable: str = "usvg") -> str:
    """Expand CSS/references and outline text using the installed usvg fonts."""
    check_static_source(svg)
    source = subprocess.run([executable, "-", "-c"], input=svg.encode("utf-8"),
                            stdout=subprocess.PIPE, check=True)
    from .patterns import expand_normalized_patterns

    return expand_normalized_patterns(source.stdout.decode("utf-8"))


def normalize_with_rsvg(svg: str, executable: str = "rsvg-convert") -> str:
    """Record librsvg's static drawing as Cairo vector paths, including glyphs."""
    check_static_source(svg)
    source = subprocess.run([executable, "-f", "svg"], input=svg.encode("utf-8"),
                            stdout=subprocess.PIPE, check=True)
    drawing = source.stdout.decode("utf-8")
    root = ET.fromstring(drawing)
    if any(node.tag.split("}")[-1] == "image" for node in root.iter()):
        raise ValueError("librsvg produced a bitmap for this drawing or effect; try the original SVG")
    return drawing


def convert_auto(svg: str) -> tuple[str, str]:
    """Use installed vector preprocessors when appropriate. Return TeX and route."""
    has_text = any(node.tag.rsplit("}", 1)[-1] == "text" for node in ET.fromstring(svg).iter())
    routes = ("rsvg", "usvg", "native") if has_text else ("native", "usvg", "rsvg")
    reasons = []
    for route in routes:
        try:
            source = svg
            if route != "native":
                executable = shutil.which("usvg" if route == "usvg" else "rsvg-convert")
                if not executable:
                    reasons.append(f"{route}: executable unavailable")
                    continue
                normalizer = normalize_svg if route == "usvg" else normalize_with_rsvg
                source = normalizer(svg, executable)
            return convert_svg(source), route
        except (ValueError, OSError, ET.ParseError, subprocess.CalledProcessError) as error:
            reasons.append(f"{route}: {error}")
    raise ValueError("All available vector routes failed. " + " | ".join(reasons))


def infer_image(image: Path, upstream: Path, python: str) -> str:
    """Run the pinned upstream entry point in an isolated output directory."""
    script = upstream.resolve() / "infer_hf.py"
    if not script.is_file():
        raise ValueError("Missing infer_hf.py. Run git submodule update --init or pass --upstream DIR.")
    if not image.is_file():
        raise FileNotFoundError(image)
    interpreter = str(Path(python).resolve()) if Path(python).is_file() else python
    with tempfile.TemporaryDirectory(prefix="unlimited-svg-") as temporary:
        subprocess.run([interpreter, str(script), str(image.resolve())], cwd=temporary, check=True)
        svg = (Path(temporary) / "output.svg").read_text(encoding="utf-8-sig")
    if ET.fromstring(svg).tag.split("}")[-1] != "svg":
        raise ValueError("Upstream output has no SVG root element")
    return svg


def upstream_directory() -> Path:
    if os.environ.get("UNLIMITED_SVG_DIR"):
        return Path(os.environ["UNLIMITED_SVG_DIR"])
    local = Path.cwd() / "vendor" / "Unlimited-SVG"
    return local if local.is_dir() else Path(__file__).resolve().parents[2] / "vendor" / "Unlimited-SVG"


def write_text(path: Path, data: str) -> None:
    """Replace only after the complete file has been written on the same volume."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
        temporary = Path(output.name)
    try:
        temporary.write_text(data, encoding="utf-8")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
