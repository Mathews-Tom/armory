"""Tests for themes, highlighted nodes and the preview command."""

from __future__ import annotations

import os
import re
import stat
import sys
import time
from pathlib import Path
from xml.etree import ElementTree

import pytest

from engine import commands, preview
from engine.compare import compare_specs
from engine.drawio import emit_drawio
from engine.icons import BundledGenericIconLookup
from engine.model import DIAGRAM_SHAPES
from engine.pipeline import RenderResult, render
from engine.spec import SpecError, load_spec
from engine.theme import DARK, LIGHT, THEMES, contrast
from engine.theme_checks import theme_pairs

NODE_A = {
    "architecture": "service: database, sublabel: second",
    "flowchart": "sublabel: second",
    "state": "sublabel: second",
    "erd": "fields: [{name: id, type: uuid, key: pk}]",
    "class": "shape: interface, attributes: ['+id: UUID'], methods: ['+run()']",
    "sequence": "shape: actor, sublabel: second",
}
EDGE = {"erd": ", from_count: 1, to_count: 0..*"}


def _spec(diagram_type: str, head: str = "", extra: str = "") -> str:
    return (
        f"{head}\ntype: {diagram_type}\ntitle: Title\nzones: [{{id: z, label: Zone}}]\n"
        f"nodes: [{{id: a, label: First, {NODE_A[diagram_type]}{extra}}}, {{id: b, zone: z}}]\n"
        f"edges: [{{from: a, to: b, label: calls{EDGE.get(diagram_type, '')}}}]\n"
    )


def _render(spec_text: str) -> RenderResult:
    return render(load_spec(spec_text), BundledGenericIconLookup(), "showcase")


def _drawio(spec_text: str) -> str:
    return emit_drawio(load_spec(spec_text), _render(spec_text))


def _codes(spec_text: str) -> list[str]:
    return [diagnostic.code for diagnostic in _render(spec_text).diagnostics]


def _colors(markup: str) -> set[str]:
    return {color.upper() for color in re.findall(r"#[0-9a-fA-F]{6}\b", markup)}


@pytest.mark.parametrize("name", THEMES)
def test_built_in_theme_meets_its_own_contrast_rule(name: str) -> None:
    assert [pair for pair in theme_pairs(THEMES[name]) if not pair.readable] == []


def test_contrast_matches_the_wcag_reference_values() -> None:
    assert contrast("#000", "#FFFFFF") == pytest.approx(21)
    assert contrast("#777777", "#FFFFFF") == pytest.approx(4.48, abs=0.01)


@pytest.mark.parametrize("diagram_type", DIAGRAM_SHAPES)
class TestEveryType:
    def test_dark_theme_leaves_no_light_color_behind(self, diagram_type: str) -> None:
        text = _spec(diagram_type, "theme: dark")
        only_light = {
            color
            for color in (
                LIGHT.canvas,
                LIGHT.surface,
                LIGHT.header,
                LIGHT.text,
                LIGHT.detail,
                LIGHT.muted,
                LIGHT.node,
                LIGHT.zone,
                *LIGHT.lines.values(),
            )
            if color != LIGHT.icon or diagram_type != "architecture"
        } - {DARK.zone}

        assert _codes(text) == []
        assert _colors(_render(text).svg) & only_light == set()
        assert _colors(_drawio(text)) & only_light == set()
        assert DARK.canvas in _render(text).svg

    def test_highlight_changes_color_and_not_geometry(self, diagram_type: str) -> None:
        plain, marked = (
            _render(_spec(diagram_type, extra=extra))
            for extra in ("", ", highlight: true")
        )

        assert marked.node_boxes == plain.node_boxes
        assert [r.points for r in marked.routed_edges] == [
            r.points for r in plain.routed_edges
        ]
        assert LIGHT.accent not in plain.svg
        root = ElementTree.fromstring(marked.svg)
        groups = {
            name: ElementTree.tostring(group, encoding="unicode")
            for name in ("node-a", "node-b")
            if (group := root.find(f".//*[@id='{name}']")) is not None
        }
        assert LIGHT.accent in groups["node-a"]
        assert LIGHT.accent not in groups["node-b"]
        accent = LIGHT.accent.removeprefix("#")
        assert accent in _drawio(_spec(diagram_type, extra=", highlight: true"))


class TestCustomTheme:
    def test_own_colors_replace_the_base(self) -> None:
        text = _spec(
            "class",
            'theme: {base: dark, canvas: "#000", accent: "#FFB020", line: "#00FFFF"}',
            ", highlight: true",
        )
        svg = _render(text).svg

        assert _codes(text) == []
        assert all(
            color in svg for color in ('"#000"', "#FFB020", "#00FFFF", DARK.surface)
        )
        assert 'background="#000"' in _drawio(text)

    @pytest.mark.parametrize(
        ("theme", "extra"),
        [
            ('{text: "#CCCCCC"}', ""),
            ('{canvas: "#1F2937"}', ""),
            ('{base: dark, line: "#1E293B"}', ""),
            ("dark", ', color: "#232F3E"'),
        ],
    )
    def test_unreadable_colors_block_delivery(self, theme: str, extra: str) -> None:
        result = _render(_spec("flowchart", f"theme: {theme}", extra))

        assert not result.ok
        assert {d.code for d in result.errors} == {"theme/low-contrast"}

    @pytest.mark.parametrize(
        ("theme", "nodes"),
        [
            # `control` and `event` lines would be too pale here, but none is drawn.
            ('{canvas: "#F0F0F0", muted: "#555555"}', "{id: a}, {id: b}"),
            # No second line, field type or frame is drawn in `muted`.
            ('{base: dark, muted: "#0F172A"}', "{id: a}, {id: b}"),
            # Official colours of AWS and GCP services.
            ("dark", '{id: a, color: "#232F3E"}, {id: b, color: "#FFCA28"}'),
        ],
    )
    def test_readable_diagram_is_not_refused(self, theme: str, nodes: str) -> None:
        assert (
            _codes(f"theme: {theme}\nnodes: [{nodes}]\nedges: [{{from: a, to: b}}]")
            == []
        )

    def test_region_title_unreadable_in_drawio_is_refused(self) -> None:
        text = (
            'theme: {canvas: "#292929", surface: "#292929", text: "#FFFFFF", zone: "#CCAAFF"}\n'
            "type: flowchart\nzones: [{id: z, kind: region}]\n"
            'nodes: [{id: a, zone: z, color: "#FFFFFF"}]'
        )

        assert _codes(text) == []
        assert _codes(text.replace(', zone: "#CCAAFF"', "")) != []

    def test_white_icon_on_a_white_tile_is_refused(self) -> None:
        text = 'theme: dark\nnodes: [{id: a, service: database, color: "#F1F5F9"}]'

        assert _codes(text) == ["theme/low-contrast"]

    def test_source_badge_stays_readable_on_any_background(self) -> None:
        theme = load_spec(
            'theme: {canvas: "#101418", surface: "#1E293B", header: "#26323F"}\nnodes: [{id: a}]'
        ).theme

        assert contrast(theme.badge, theme.surface) >= 4.5

    def test_own_zone_color_reaches_every_kind_in_drawio(self) -> None:
        kinds = ("generic", "region", "security")
        zones = ", ".join(f"{{id: z-{kind}, kind: {kind}}}" for kind in kinds)
        nodes = ", ".join(f"{{id: {kind}, zone: z-{kind}}}" for kind in kinds)
        text = f'theme: {{base: dark, zone: "#FFB020"}}\nzones: [{zones}]\nnodes: [{nodes}]'

        assert _drawio(text).count("strokeColor=#FFB020") == len(kinds)

    def test_light_theme_accepts_every_node_color(self) -> None:
        assert _codes(_spec("flowchart", extra=', color: "#FFFFFF"')) == []

    @pytest.mark.parametrize(
        ("head", "extra", "code"),
        [
            ("theme: neon", "", "spec/invalid-theme"),
            ("theme: [dark]", "", "spec/invalid-theme"),
            ("theme: {base: [dark]}", "", "spec/invalid-theme"),
            ('theme: {font: "#123456"}', "", "spec/invalid-theme"),
            ("theme: {accent: red}", "", "spec/invalid-theme"),
            ("theme:\n  accent: #FF0000", "", "spec/invalid-theme"),
            ("", ", color: ", "spec/invalid-color"),
            ("", ", color: 123456", "spec/invalid-color"),
            ("", ", color: red", "spec/invalid-color"),
            ("", ", color: '#FF00001'", "spec/invalid-color"),
            ("", ", color: 'red\"/><g'", "spec/invalid-color"),
            ("", ", highlight: 1", "spec/invalid-node-boolean"),
        ],
    )
    def test_malformed_setting_is_refused(
        self, head: str, extra: str, code: str
    ) -> None:
        with pytest.raises(SpecError) as caught:
            load_spec(_spec("flowchart", head, extra))

        assert caught.value.diagnostic.code == code


def test_a_third_highlight_is_a_warning() -> None:
    nodes = ", ".join(f"{{id: n{i}, highlight: true}}" for i in range(3))

    diagnostics = _render(f"type: flowchart\nnodes: [{nodes}]\n").diagnostics
    assert [(d.code, d.severity) for d in diagnostics] == [
        ("theme/too-many-highlights", "warning")
    ]


def test_compare_reports_a_changed_highlight() -> None:
    base = "nodes: [{id: a}]"
    (change,) = compare_specs(
        load_spec(base), load_spec("nodes: [{id: a, highlight: true}]")
    )["nodes"]

    assert change["changed_fields"] == [
        {"path": "/highlight", "base": False, "head": True}
    ]


@pytest.mark.parametrize(
    ("base", "head", "status"),
    [
        ("nodes: [{id: a}]", "theme: dark\nnodes: [{id: a}]", "unchanged"),
        (
            'nodes: [{id: a, color: "#7C8BA1"}]',
            'theme: dark\nnodes: [{id: a, color: "#7C8BA1"}]',
            "unchanged",
        ),
        (
            "theme: dark\nnodes: [{id: a}]",
            'theme: dark\nnodes: [{id: a, color: "#3A3A3A"}]',
            "changed",
        ),
    ],
)
def test_compare_reports_only_authored_colors(
    base: str, head: str, status: str
) -> None:
    (node,) = compare_specs(load_spec(base), load_spec(head))["nodes"]

    assert node["status"] == [status]


PNG = b"\x89PNG\r\n\x1a\n...IEND\xaeB`\x82"


@pytest.mark.skipif(os.name != "posix", reason="uses script files as converters")
class TestPreview:
    def _converter(self, folder: Path, name: str, body: str) -> None:
        """Install a stand-in converter that writes to the path it is given."""
        script = folder / name
        script.write_text(
            f"#!{sys.executable}\nimport subprocess, sys, time\n"
            "png = next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--screenshot=')),"
            " None) or sys.argv[sys.argv.index('-o') + 1]\n"
            f"PNG = {PNG!r}\n{body}\n"
        )
        script.chmod(script.stat().st_mode | stat.S_IXUSR)

    def _run(
        self, folder: Path, monkeypatch: pytest.MonkeyPatch, size: str = "400"
    ) -> tuple[int, Path]:
        monkeypatch.setenv("PATH", str(folder))
        monkeypatch.setattr(preview, "_BROWSERS", ("chromium",))
        svg, png = folder / "d.svg", folder / "d.png"
        svg.write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="100"/>'
        )
        return commands.main(["preview", str(svg), "-o", str(png)]), png

    @pytest.mark.parametrize(
        ("width", "expected"), [("400", "800x200, 2x"), ("8000", "2000x25, 0.25x")]
    )
    def test_reports_the_size_and_scale(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        width: str,
        expected: str,
    ) -> None:
        self._converter(tmp_path, "rsvg-convert", "open(png, 'wb').write(PNG)")

        code, png = self._run(tmp_path, monkeypatch, width)

        assert code == 0
        assert png.read_bytes() == PNG
        assert expected in capsys.readouterr().out

    def test_browser_that_does_not_exit_is_stopped_with_its_helpers(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        helper_pid = tmp_path / "helper"
        self._converter(
            tmp_path,
            "chromium",
            "helper = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
            f"open({str(helper_pid)!r}, 'w').write(str(helper.pid))\n"
            "open(png, 'wb').write(PNG)\ntime.sleep(60)",
        )
        started = time.monotonic()

        code, png = self._run(tmp_path, monkeypatch)

        assert code == 0
        assert png.read_bytes() == PNG
        assert time.monotonic() - started < 30
        for _ in range(100):
            try:
                os.kill(int(helper_pid.read_text()), 0)
            except ProcessLookupError:
                break
            time.sleep(0.05)
        else:
            pytest.fail("the browser's helper is still running")

    def test_svg_is_never_overwritten_with_its_preview(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self._converter(tmp_path, "rsvg-convert", "open(png, 'wb').write(PNG)")
        self._run(tmp_path, monkeypatch)
        svg = tmp_path / "d.svg"
        before = svg.read_bytes()

        assert commands.main(["preview", str(svg), "-o", str(svg)]) == 2
        assert svg.read_bytes() == before

    def test_failed_copy_keeps_the_earlier_preview(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self._converter(tmp_path, "rsvg-convert", "open(png, 'wb').write(PNG)")
        (tmp_path / "d.png").write_bytes(b"earlier")

        def disk_full(source: Path, target: Path) -> None:
            Path(target).write_bytes(b"half")
            raise OSError("no space left on device")

        monkeypatch.setattr("engine.preview.shutil.copyfile", disk_full)
        code, png = self._run(tmp_path, monkeypatch)

        assert code == 2
        assert png.read_bytes() == b"earlier"
        assert not list(tmp_path.glob(".diagram-preview-*"))

    def test_termination_stops_the_converter(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        pid_file = tmp_path / "pid"
        self._converter(
            tmp_path,
            "rsvg-convert",
            "import os, signal\n"
            f"open({str(pid_file)!r}, 'w').write(str(os.getpid()))\n"
            "os.kill(os.getppid(), signal.SIGTERM)\ntime.sleep(60)",
        )

        with pytest.raises(SystemExit):
            self._run(tmp_path, monkeypatch)

        with pytest.raises(ProcessLookupError):
            os.kill(int(pid_file.read_text()), 0)

    @pytest.mark.parametrize(
        ("converter", "size", "code"),
        [
            (None, "400", "preview/no-converter"),
            ("sys.exit('no fonts')", "400", "preview/failed"),
            ("open(png, 'wb').write(PNG[:9])", "400", "preview/failed"),
            ("open(png, 'wb').write(PNG)", "wide", "preview/failed"),
            ("open(png, 'wb').write(PNG)", "inf", "preview/failed"),
        ],
    )
    def test_failure_is_reported_and_writes_nothing(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        converter: str | None,
        size: str,
        code: str,
    ) -> None:
        if converter:
            self._converter(tmp_path, "rsvg-convert", converter)

        exit_code, png = self._run(tmp_path, monkeypatch, size)

        assert exit_code == 1
        assert not png.exists()
        assert code in capsys.readouterr().err
