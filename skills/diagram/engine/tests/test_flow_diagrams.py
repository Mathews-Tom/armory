"""Tests for flowcharts and state diagrams."""

from __future__ import annotations

import json
import re
from itertools import pairwise
from pathlib import Path
from xml.etree import ElementTree

import pytest

from engine import commands
from engine.compare import compare_specs
from engine.connectors import ARROW_HEAD_LENGTH
from engine.drawio import emit_drawio
from engine.geometry_checks import count_crossings
from engine.icons import IconRef
from engine.layout import NODE_LABEL_FONT_SIZE, Box, text_width
from engine.pipeline import RenderResult, render
from engine.shapes import DATA_SLANT, MAX_TERMINAL_RADIUS
from engine.spec import SpecError, load_spec

REFUND_FLOW = """
type: flowchart
title: Refund approval
nodes:
  - {id: start, label: Request received, shape: terminal}
  - {id: amount, label: "Amount over $500?", shape: decision}
  - {id: manager, label: Manager review, sublabel: within one business day, shape: decision}
  - {id: auto, label: Auto approve}
  - {id: reject, label: Reject}
  - {id: pay, label: Issue refund, shape: subprocess}
  - {id: closed, label: Closed, shape: terminal}
edges:
  - {from: start, to: amount}
  - {from: amount, to: manager, label: yes}
  - {from: amount, to: auto, label: no}
  - {from: manager, to: reject, label: deny}
  - {from: manager, to: pay, label: approve}
  - {from: auto, to: pay}
  - {from: reject, to: amount, label: appeal}
  - {from: pay, to: closed}
"""

ORDER_STATES = """
type: state
nodes:
  - {id: begin, shape: start}
  - {id: draft, label: Draft}
  - {id: waiting, label: Awaiting payment}
  - {id: result, shape: choice}
  - {id: shipped, label: Shipped}
  - {id: cancelled, label: Cancelled}
  - {id: finish, shape: end}
edges:
  - {from: begin, to: draft}
  - {from: draft, to: draft, label: edit}
  - {from: draft, to: waiting, label: submit}
  - {from: waiting, to: result, label: payment result}
  - {from: result, to: shipped, label: paid}
  - {from: result, to: waiting, label: retry}
  - {from: result, to: cancelled, label: failed}
  - {from: shipped, to: finish}
  - {from: cancelled, to: finish}
"""


def _no_icons(provider: str, service_slug: str) -> IconRef | None:
    raise AssertionError(f"looked up an icon: {provider}/{service_slug}")


def _render(spec_text: str) -> RenderResult:
    return render(load_spec(spec_text), _no_icons, "showcase")


def _codes(spec_text: str) -> list[str]:
    return [diagnostic.code for diagnostic in _render(spec_text).diagnostics]


def _distance_inside_diamond(box: Box, point: tuple[float, float]) -> float:
    """Return 1 on the outline, less inside, more outside."""
    x, y = point
    return abs(x - box.x - box.w / 2) / (box.w / 2) + abs(y - box.y - box.h / 2) / (
        box.h / 2
    )


@pytest.mark.parametrize("direction", ["LR", "TB"])
@pytest.mark.parametrize("flow", [REFUND_FLOW, ORDER_STATES])
def test_complete_flow_passes_the_strictest_checks(flow: str, direction: str) -> None:
    assert _codes(f"direction: {direction}\n{flow}") == []


class TestText:
    def test_unquoted_yes_and_no_stay_branch_labels(self) -> None:
        spec = load_spec(REFUND_FLOW)

        assert [edge.label for edge in spec.edges][1:3] == ["yes", "no"]

    def test_blank_label_counts_as_missing(self) -> None:
        assert _codes(REFUND_FLOW.replace("label: yes", "label:")) == [
            "flow/unlabelled-branch"
        ]
        assert load_spec("nodes: [{id: a, label: }]\n").nodes[0].label == "a"

    def test_a_value_shared_by_alias_keeps_its_type_elsewhere(self) -> None:
        spec = load_spec(
            "sources:\n"
            f"  - {{id: 7, revision: '{'a' * 40}', path: x.py, lines: [&line 1, 2]}}\n"
            "base: &base {label: no}\n"
            "nodes:\n"
            "  - {id: a, label: *line, sources: [7]}\n"
            "  - {<<: *base, id: b}\n"
        )

        assert spec.sources[0].lines == (1, 2)
        assert [node.label for node in spec.nodes] == ["1", "no"]
        assert spec.nodes[0].sources == ("7",)

    def test_numeric_ids_and_labels_are_text(self) -> None:
        spec = load_spec(
            "nodes: [{id: 1, label: 404}, {id: 2}]\nedges: [{from: 1, to: 2}]\n"
        )

        assert [(node.id, node.label) for node in spec.nodes] == [
            ("1", "404"),
            ("2", "2"),
        ]
        assert (spec.edges[0].src, spec.edges[0].dst) == ("1", "2")

    def test_box_grows_with_its_text(self) -> None:
        word = "Reconciliationreportgenerator" * 2
        result = _render(
            "type: flowchart\nnodes:\n"
            "  - {id: short, label: Go}\n"
            f"  - {{id: wide, label: {word}}}\n"
            f"  - {{id: tall, label: {'several words ' * 12}}}\n"
        )
        boxes = result.node_boxes

        assert boxes["wide"].w > text_width(word, NODE_LABEL_FONT_SIZE)
        assert boxes["tall"].h > boxes["short"].h
        assert boxes["tall"].w < boxes["wide"].w
        assert result.diagnostics == []

    def test_full_width_text_gets_full_width_room(self) -> None:
        label = "提交退款申请并等待客服人员确认，然后通知客户。"
        result = _render(f"type: flowchart\nnodes:\n  - {{id: a, label: {label}}}\n")
        group = ElementTree.fromstring(result.svg).find(".//*[@id='node-a']")
        assert group is not None
        lines = list(group.itertext())

        assert "".join(lines) == label
        assert max(map(len, lines)) * NODE_LABEL_FONT_SIZE < result.node_boxes["a"].w
        assert not any(line.startswith(("，", "。")) for line in lines)

    def test_full_width_capitals_are_as_wide_as_other_full_width_text(self) -> None:
        assert text_width("ＡＢ", 10) == text_width("ａｂ", 10) == 20

    def test_every_word_is_drawn(self) -> None:
        label = "Which severity is it according to the published policy?"
        root = ElementTree.fromstring(
            _render(
                "type: flowchart\nnodes:\n"
                f"  - {{id: a, label: '{label}', shape: decision}}\n"
                "  - {id: b}\n  - {id: c}\n"
                "edges:\n"
                "  - {from: a, to: b, label: low}\n"
                "  - {from: a, to: c, label: high}\n"
            ).svg
        )
        group = root.find(".//*[@id='node-a']")
        assert group is not None

        assert " ".join(group.itertext()) == label


class TestLineEnds:
    @pytest.mark.parametrize("direction", ["LR", "TB"])
    def test_lines_meet_the_slope_of_a_diamond(self, direction: str) -> None:
        result = _render(
            f"direction: {direction}\ntype: flowchart\nnodes:\n"
            "  - {id: a}\n  - {id: b}\n"
            "  - {id: d, label: 'Enough?', shape: decision}\n"
            + "".join(f"  - {{id: t{i}}}\n" for i in range(4))
            + "edges:\n  - {from: a, to: d}\n  - {from: b, to: d}\n"
            + "".join(f"  - {{from: d, to: t{i}, label: case {i}}}\n" for i in range(4))
        )
        box = result.node_boxes["d"]
        leaving = [r.points[0] for r in result.routed_edges if r.edge.src == "d"]
        arriving = [r.points[-1] for r in result.routed_edges if r.edge.dst == "d"]
        shift = (0, ARROW_HEAD_LENGTH) if direction == "TB" else (ARROW_HEAD_LENGTH, 0)

        assert len(set(leaving)) == 4
        for point in leaving:
            assert _distance_inside_diamond(box, point) == pytest.approx(1)
        for x, y in arriving:
            tip = (x + shift[0], y + shift[1])
            assert _distance_inside_diamond(box, tip) == pytest.approx(1)

    def test_two_branches_leave_from_different_corners(self) -> None:
        result = _render(REFUND_FLOW)
        box = result.node_boxes["amount"]
        yes, no = result.routed_edges[1:3]

        assert yes.points[0] == (box.x + box.w / 2, box.y2)
        assert no.points[0] in [
            (box.x, box.y + box.h / 2),
            (box.x2, box.y + box.h / 2),
        ]

    def test_a_loop_back_leaves_the_way_ahead_to_the_other_branch(self) -> None:
        result = _render(
            "type: state\nnodes:\n"
            "  - {id: wait}\n  - {id: result, shape: choice}\n  - {id: paid}\n"
            "edges:\n"
            "  - {from: wait, to: result}\n"
            "  - {from: result, to: wait, label: retry}\n"
            "  - {from: result, to: paid, label: ok}\n"
        )
        box, onward = result.node_boxes["result"], result.routed_edges[2]

        assert onward.points[0] == (box.x2, box.y + box.h / 2)

    def test_lines_meet_the_side_of_a_tall_terminal(self) -> None:
        result = _render(
            "type: flowchart\ndirection: LR\nnodes:\n"
            + "".join(f"  - {{id: s{i}}}\n" for i in range(12))
            + "  - {id: done, shape: terminal}\nedges:\n"
            + "".join(f"  - {{from: s{i}, to: done}}\n" for i in range(12))
        )
        box = result.node_boxes["done"]
        gaps = [box.x - routed.points[-1][0] for routed in result.routed_edges]
        radius = MAX_TERMINAL_RADIUS

        assert box.h > 2 * radius
        assert sum(gap == ARROW_HEAD_LENGTH for gap in gaps) > 6
        assert min(gaps) > ARROW_HEAD_LENGTH - radius

    def test_corners_never_add_a_crossing(self) -> None:
        spec_text = (
            "type: flowchart\ndirection: LR\nnodes:\n"
            "  - {id: a, shape: terminal}\n  - {id: b}\n"
            "  - {id: c, shape: decision}\n  - {id: d}\n"
            "  - {id: e, shape: decision}\n  - {id: f, shape: terminal}\n"
            "edges:\n"
            "  - {from: a, to: b}\n  - {from: b, to: c}\n"
            "  - {from: c, to: d, label: yes}\n  - {from: c, to: b, label: no}\n"
            "  - {from: d, to: e}\n"
            "  - {from: e, to: f, label: yes}\n  - {from: e, to: b, label: no}\n"
        )

        assert count_crossings(_render(spec_text).routed_edges) == 0

    def test_lines_into_one_end_state_keep_their_distance(self) -> None:
        result = _render(
            "type: state\nnodes:\n"
            + "".join(f"  - {{id: s{i}}}\n" for i in range(5))
            + "  - {id: done, shape: end}\nedges:\n"
            + "".join(f"  - {{from: s{i}, to: done}}\n" for i in range(5))
        )
        heights = sorted(routed.points[-1][1] for routed in result.routed_edges)

        assert min(b - a for a, b in pairwise(heights)) >= 10
        assert result.diagnostics == []


class TestFlowLogic:
    @pytest.mark.parametrize(
        ("old", "new", "code"),
        [
            ("label: yes", "label: ''", "flow/unlabelled-branch"),
            ("label: yes", "label: No", "flow/duplicate-branch"),
            (
                "  - {from: amount, to: auto, label: no}\n",
                "  - {from: start, to: auto}\n",
                "flow/single-branch",
            ),
            (
                "  - {from: amount, to: auto, label: no}\n",
                "  - {from: amount, to: pay, label: no}\n",
                "flow/unreachable-node",
            ),
        ],
    )
    def test_flowchart_mistakes_block(self, old: str, new: str, code: str) -> None:
        assert old in REFUND_FLOW

        assert _codes(REFUND_FLOW.replace(old, new, 1)) == [code]

    def test_a_loop_back_to_the_start_terminal_keeps_it_an_entry(self) -> None:
        looped = f"{REFUND_FLOW}  - {{from: auto, to: start}}\n"
        second_flow = "  - {id: x, shape: terminal}\n  - {id: y}\nedges:\n"

        assert _codes(looped) == []
        assert "flow/unreachable-node" not in _codes(
            looped.replace("edges:\n", second_flow, 1) + "  - {from: x, to: y}\n"
        )
        assert "flow/unreachable-node" in _codes(
            looped.replace("edges:\n", "  - {id: orphan}\nedges:\n", 1)
        )

    def test_an_unconnected_terminal_is_unreachable(self) -> None:
        orphan = "  - {id: orphan, shape: terminal}\nedges:\n"

        assert _codes(REFUND_FLOW.replace("edges:\n", orphan, 1)) == [
            "flow/unreachable-node"
        ]

    @pytest.mark.parametrize(
        ("edge", "code"),
        [
            ("{from: draft, to: begin}", "flow/into-start"),
            ("{from: finish, to: draft}", "flow/out-of-end"),
        ],
    )
    def test_state_markers_keep_their_meaning(self, edge: str, code: str) -> None:
        assert code in _codes(f"{ORDER_STATES}  - {edge}\n")

    def test_excerpt_without_an_entry_is_accepted(self) -> None:
        assert _codes("type: state\nnodes: [{id: a}, {id: b}]\n") == []

    def test_architecture_diagrams_are_not_checked_for_flow(self) -> None:
        assert _codes("nodes: [{id: a}, {id: b}]\n") == []

    @pytest.mark.parametrize("diagram", ["flowchart", "state"])
    def test_receipt_counts_the_flow_check(
        self,
        diagram: str,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        totals = []
        for name in ("architecture", diagram):
            path = tmp_path / f"{name}.yaml"
            path.write_text(f"type: {name}\nnodes: [{{id: a}}]\n", encoding="utf-8")
            assert commands.main(["validate", str(path), "--json"]) == 0
            validation = json.loads(capsys.readouterr().out)["validation"]
            totals.append(validation["checks_total"])

        assert totals[1] == totals[0] + 1


@pytest.mark.parametrize(
    ("spec_text", "code"),
    [
        ("type: mindmap\nnodes: [{id: a}]\n", "spec/unknown-type"),
        ("type: [state]\nnodes: [{id: a}]\n", "spec/unknown-type"),
        ("nodes: [{id: a, shape: decision}]\n", "spec/invalid-shape"),
        ("type: state\nnodes: [{id: a, shape: decision}]\n", "spec/invalid-shape"),
        ("type: flowchart\nnodes: [{id: a, service: s3}]\n", "spec/undrawn-field"),
        (
            "type: state\nnodes: [{id: a, shape: start, label: Go}]\n",
            "spec/undrawn-field",
        ),
        (
            "type: state\nprofile: deployment-ownership\nnodes: [{id: a}]\n",
            "spec/profile-type-mismatch",
        ),
        ("nodes: [{id: a, label: Paid?, zone: z}]\n", "spec/invalid-yaml"),
        ("nodes: [{id: a, label: {{name}}}]\n", "spec/invalid-yaml"),
        ("nodes: [{id: a, label: '\x1b'}]\n", "spec/invalid-yaml"),
    ],
)
def test_undrawable_specs_are_refused(spec_text: str, code: str) -> None:
    with pytest.raises(SpecError) as raised:
        load_spec(spec_text)

    assert raised.value.diagnostic.code == code


@pytest.mark.parametrize("field", ["type: 2024-01-01", "type: [{2024-01-01: 1, a: 2}]"])
def test_refused_values_still_produce_a_receipt(
    field: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "spec.yaml"
    path.write_text(f"{field}\nnodes: [{{id: a}}]\n", encoding="utf-8")

    assert commands.main(["validate", str(path), "--json"]) == 1
    receipt = json.loads(capsys.readouterr().out)
    assert receipt["diagnostics"][0]["code"] == "spec/unknown-type"


def test_drawio_uses_native_editable_shapes() -> None:
    spec = load_spec(REFUND_FLOW.replace("Auto approve", "'Approve <fast> & close'", 1))
    root = ElementTree.fromstring(emit_drawio(spec, render(spec, _no_icons)))
    cells = {cell.get("id"): cell for cell in root.iter("mxCell")}

    assert "rhombus;" in (cells["node-amount"].get("style") or "")
    assert "shape=process;" in (cells["node-pay"].get("style") or "")
    assert cells["node-auto"].get("value") == "<b>Approve &lt;fast&gt; &amp; close</b>"
    assert "icon-amount" not in cells


def test_drawio_keeps_the_line_breaks_that_fit_the_shape() -> None:
    spec = load_spec(REFUND_FLOW)
    result = render(spec, _no_icons)
    root = ElementTree.fromstring(emit_drawio(spec, result))
    value = next(
        cell.get("value") or ""
        for cell in root.iter("mxCell")
        if cell.get("id") == "node-manager"
    )
    drawn = ElementTree.fromstring(result.svg).find(".//*[@id='node-manager']")
    assert drawn is not None

    assert re.sub("<[^>]*>", "|", value).strip("|").split("|||") == [
        line for line in drawn.itertext()
    ]


@pytest.mark.parametrize("shape", ["process", "decision", "terminal", "data"])
def test_drawio_arrow_tips_touch_the_outline(shape: str) -> None:
    spec = load_spec(
        "type: flowchart\ndirection: LR\n"
        f"nodes: [{{id: a}}, {{id: b, shape: {shape}}}]\n"
        "edges: [{id: ab, from: a, to: b}]\n"
    )
    result = render(spec, _no_icons)
    root = ElementTree.fromstring(emit_drawio(spec, result))
    style = next(c.get("style") or "" for c in root.iter("mxCell") if c.get("edge"))
    entry = float(style.split("entryX=")[1].split(";")[0]) * result.node_boxes["b"].w

    assert entry == pytest.approx(DATA_SLANT / 2 if shape == "data" else 0, abs=0.1)


def test_compare_reports_a_changed_shape() -> None:
    base = "type: flowchart\nnodes: [{id: a, shape: process}]\n"
    head = base.replace("process", "data")

    comparison = compare_specs(load_spec(base), load_spec(head))

    assert comparison["nodes"][0]["changed_fields"] == [
        {"path": "/shape", "base": "process", "head": "data"}
    ]


def test_marker_ids_never_appear_as_text() -> None:
    result = _render(ORDER_STATES)

    assert ">begin<" not in result.svg
    assert ">finish<" not in result.svg
