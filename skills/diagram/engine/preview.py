"""Turn a delivered SVG into a PNG, so its author can look at the drawing."""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import tempfile
import time
from collections.abc import Callable
from contextlib import suppress
from math import inf
from pathlib import Path
from xml.etree import ElementTree

MAX_SIDE = 2000
MAX_SCALE = 2.0
_TIMEOUT_SECONDS = 60
_BROWSERS = (
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
    "chrome",
    "msedge",
    "microsoft-edge",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
)
_SVG_TAG = "{http://www.w3.org/2000/svg}svg"
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_PNG_END = b"IEND\xaeB`\x82"


class PreviewError(RuntimeError):
    """A preview that could not be made; `missing` when no converter is installed."""

    def __init__(self, message: str, *, missing: bool = False) -> None:
        super().__init__(message)
        self.missing = missing


def _svg_size(svg_path: Path) -> tuple[float, float]:
    """Read the size the renderer wrote on the SVG's root element."""
    try:
        root = ElementTree.fromstring(svg_path.read_bytes())
        width, height = float(root.get("width", "")), float(root.get("height", ""))
    except (ElementTree.ParseError, ValueError, LookupError) as exc:
        raise PreviewError(f"{str(svg_path)!r} is not an SVG with a size") from exc
    if root.tag != _SVG_TAG:
        raise PreviewError(f"{str(svg_path)!r} is not an SVG")
    if not (0 < width < inf and 0 < height < inf):
        raise PreviewError(f"{str(svg_path)!r} has no drawable area")
    return width, height


def _is_complete_png(path: Path) -> bool:
    if not path.is_file():
        return False
    data = path.read_bytes()
    return data.startswith(_PNG_SIGNATURE) and data.endswith(_PNG_END)


def _stop(process: subprocess.Popen[bytes]) -> None:
    """Stop a converter and its helpers; a browser starts several."""
    if os.name == "posix":
        # The group is the converter's own, and can outlive it.
        with suppress(ProcessLookupError, PermissionError):
            os.killpg(process.pid, signal.SIGKILL)
    else:
        process.kill()
    process.wait()


def _run_until_written(command: list[str], png: Path) -> None:
    """Run a converter until the PNG is whole, then stop it.

    Chrome can write its screenshot at once and still not exit for a minute.
    """
    log_path = png.with_suffix(".log")
    with log_path.open("wb") as log:
        try:
            process = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                start_new_session=True,
            )
        except OSError as exc:
            raise PreviewError(f"{command[0]} did not start: {exc}") from exc
        try:
            deadline = time.monotonic() + _TIMEOUT_SECONDS
            while process.poll() is None and not _is_complete_png(png):
                if time.monotonic() > deadline:
                    break
                time.sleep(0.05)
        finally:
            _stop(process)
    if not _is_complete_png(png):
        detail = log_path.read_text("utf-8", "replace").strip()[-300:]
        raise PreviewError(f"{command[0]} wrote no PNG: {detail}")


def _with_rsvg(program: str, svg: Path, png: Path, size: tuple[int, int]) -> None:
    width, height = size
    source = str(svg.resolve())
    command = [program, "-w", str(width), "-h", str(height), "-o", str(png), source]
    _run_until_written(command, png)


def _with_browser(program: str, svg: Path, png: Path, size: tuple[int, int]) -> None:
    """Show the SVG scaled to the whole window and save the window."""
    width, height = size
    page = png.with_suffix(".html")
    page.write_text(
        "<!doctype html><style>*{margin:0}img{display:block}</style>"
        f'<img src="{svg.resolve().as_uri()}" width="{width}" height="{height}">',
        encoding="utf-8",
    )
    command = [
        program,
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--no-first-run",
        f"--user-data-dir={png.parent / 'profile'}",
        f"--window-size={width},{height}",
        f"--screenshot={png}",
        page.as_uri(),
    ]
    _run_until_written(command, png)


_Converter = Callable[[str, Path, Path, tuple[int, int]], None]


def _converter() -> tuple[_Converter, str]:
    program = shutil.which("rsvg-convert")
    if program:
        return _with_rsvg, program
    for name in _BROWSERS:
        program = shutil.which(name)
        if program:
            return _with_browser, program
    raise PreviewError("no program here can turn SVG into PNG", missing=True)


def _replace(source: Path, target: Path) -> None:
    """Put a finished file in place at once, so a failed copy leaves the old one."""
    with tempfile.TemporaryDirectory(
        prefix=".diagram-preview-", dir=target.parent
    ) as stage:
        copy = Path(stage) / "preview.png"
        shutil.copyfile(source, copy)
        os.replace(copy, target)


def write_preview(svg_path: Path, png_path: Path) -> tuple[int, int, float]:
    """Write the PNG and return its width, height and scale."""
    if png_path.exists() and png_path.samefile(svg_path):
        raise OSError(f"the output would overwrite the SVG {str(svg_path)!r}")
    width, height = _svg_size(svg_path)
    scale = min(MAX_SCALE, MAX_SIDE / max(width, height))
    size = (max(round(width * scale), 1), max(round(height * scale), 1))
    convert, program = _converter()
    # A browser's helpers can still be writing its profile while it is removed.
    with tempfile.TemporaryDirectory(
        prefix="diagram-preview-", ignore_cleanup_errors=True
    ) as stage:
        staged = Path(stage) / "preview.png"
        convert(program, svg_path, staged, size)
        _replace(staged, png_path)
    return *size, scale
