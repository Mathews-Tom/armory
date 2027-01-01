"""Tests for sequence diagrams."""

from __future__ import annotations

import json
from itertools import combinations, pairwise
from pathlib import Path
from xml.etree import ElementTree

import pytest

from engine import commands
from engine.compare import compare_specs
from engine.drawio import emit_drawio
from engine.icons import IconRef
from engine.layout import Box
from engine.pipeline import RenderResult, render
from engine.routing import edge_text_box, segment_box
from engine.sequence import SequenceParts
from engine.spec import SpecError, load_spec

CHECKOUT = """
type: sequence
zones:
  - {id: ours, label: A zone title much wider than the participants in it}
nodes:
  - {id: user, label: Customer, shape: actor}
  - {id: api, label: Order API, zone: ours}
  - {id: db, label: Order store, zone: ours}
  - {id: bank, label: Bank}
edges:
  - {id: place, from: user, to: api, label: Place order}
  - {id: check, from: api, to: api, label: Check the basket against the current stock}
  - block: loop
    label: up to 3 times
    edges:
      - {id: charge, from: api, to: bank, label: Charge the card with the total of the order}
      - {id: charged, from: bank, to: api, type: reply}
  - block: alt
    sections:
      - label: accepted
        edges:
          - {id: save, from: api, to: db, label: Save}
          - {id: saved, from: db, to: api, label: id, type: reply}
          - {id: done, from: api, to: user, label: Confirmed, type: reply}
      - label: declined
        edges:
          - block: opt
            label: known customer
            edges:
              - {id: note, from: api, to: api, label: Note the failure, type: async}
          - {id: refused, from: api, to: user, label: Declined, type: reply}
"""


def _no_icons(provider: str, service_slug: str) -> IconRef | None:
    raise AssertionError(f"looked up an icon: {provider}/{service_slug}")


def _render(spec_text: str) -> RenderResult:
    return render(load_spec(spec_text), _no_icons, "showcase")


def _parts(result: RenderResult) -> SequenceParts:
    assert result.sequence is not None
    return result.sequence


def _codes(spec_text: str) -> list[str]:
    return [diagnostic.code for diagnostic in _render(spec_text).diagnostics]


def _sequence(edges: str) -> str:
    return f"type: sequence\nnodes: [{{id: a}}, {{id: b}}, {{id: c}}]\nedges:\n{edges}"


def _texts(result: RenderResult) -> list[Box]:
    labels = [edge_text_box(routed) for routed in result.routed_edges]
    conditions = [
        section.text for frame in _parts(result).frames for section in frame.sections
    ]
    return [box for box in labels if box is not None] + conditions


class TestLayout:
    def test_complete_diagram_passes_the_strictest_checks(self) -> None:
        assert _codes(CHECKOUT) == []

    def test_messages_run_down_the_page_in_written_order(self) -> None:
        result = _render(CHECKOUT)

        heights = [routed.points[0][1] for routed in result.routed_edges]
        assert heights == sorted(set(heights))
        assert [routed.edge.id for routed in result.routed_edges][:4] == [
            "place",
            "check",
            "charge",
            "charged",
        ]

    def test_no_text_touches_a_lifeline_bar_or_line(self) -> None:
        result = _render(CHECKOUT)
        parts = _parts(result)
        drawn = [*parts.lifelines.values(), *(bar for _, bar in parts.bars)]
        drawn += [
            segment_box(start, end)
            for routed in result.routed_edges
            for start, end in pairwise(routed.points)
        ]
        texts = _texts(result)

        assert all(text.gap_to(box) >= 4 for text in texts for box in drawn)
        assert all(one.gap_to(other) > 0 for one, other in combinations(texts, 2))

    def test_frame_surrounds_its_messages_and_clears_other_lifelines(self) -> None:
        result = _render(
            _sequence(
                "  - {from: a, to: b, label: before}\n"
                "  - block: opt\n"
                "    label: a condition long enough to need more than one line of text\n"
                "    edges:\n"
                "      - {from: b, to: b, label: work that one participant does alone}\n"
            )
        )
        (frame,) = _parts(result).frames
        lifelines = _parts(result).lifelines
        inside = result.routed_edges[1]

        text = edge_text_box(inside)
        assert text is not None
        for box in (text, frame.sections[0].text):
            assert frame.box.x < box.x and box.x2 < frame.box.x2
        assert lifelines["a"].x < frame.box.x < lifelines["b"].x
        assert frame.box.x2 < lifelines["c"].x

    def test_listed_order_is_kept_except_to_hold_a_zone_together(self) -> None:
        result = _render(
            "type: sequence\nzones: [{id: z, label: Z}]\n"
            "nodes: [{id: a, zone: z}, {id: b}, {id: c, zone: z}, {id: d}]\n"
            "edges: [{from: a, to: b}]\n"
        )

        order = sorted(result.node_boxes, key=lambda name: result.node_boxes[name].x)
        assert order == ["a", "c", "b", "d"]
        assert result.ok

    def test_layout_needs_no_layout_engine(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setenv("PATH", str(tmp_path))
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))

        assert _render(CHECKOUT).ok


class TestActivation:
    def _spans(self, edges: str) -> list[tuple[str, int, int]]:
        """Return each bar as its participant and the messages it runs between."""
        result = _render(_sequence(edges))
        assert result.ok, result.diagnostics
        rows = [routed.points[0][1] for routed in result.routed_edges]
        return [
            (node, rows.index(bar.y), rows.index(bar.y2))
            for node, bar in _parts(result).bars
        ]

    def test_participant_is_active_from_a_call_to_its_reply(self) -> None:
        assert self._spans(
            "  - {from: a, to: b}\n"
            "  - {from: b, to: c}\n"
            "  - {from: c, to: b, type: reply}\n"
            "  - {from: b, to: a, type: reply}\n"
            "  - {from: a, to: c}\n"
            "  - {from: a, to: c, type: async}\n"
        ) == [("b", 0, 3), ("c", 1, 2)]

    def test_every_branch_can_answer_the_call_before_it(self) -> None:
        assert self._spans(
            "  - {from: a, to: b}\n"
            "  - block: alt\n"
            "    sections:\n"
            "      - {label: ok, edges: [{from: b, to: a, type: reply}]}\n"
            "      - {label: bad, edges: [{from: b, to: a, type: reply}]}\n"
        ) == [("b", 0, 2)]

    def test_a_reply_after_a_choice_answers_the_call_of_either_branch(self) -> None:
        assert self._spans(
            "  - block: alt\n"
            "    sections:\n"
            "      - {label: fast, edges: [{from: a, to: b}]}\n"
            "      - {label: slow, edges: [{from: a, to: b}]}\n"
            "  - {from: b, to: a, type: reply}\n"
        ) == [("b", 0, 2), ("b", 1, 2)]

    def test_overlapping_bars_are_offset_and_messages_end_at_their_edge(self) -> None:
        result = _render(
            _sequence(
                "  - {from: a, to: b}\n"
                "  - {from: c, to: b}\n"
                "  - {from: b, to: c, type: reply}\n"
                "  - {from: b, to: a, type: reply}\n"
            )
        )
        (_, outer), (_, inner) = _parts(result).bars

        assert outer.x < inner.x < outer.x2 < inner.x2
        from_left, from_right = result.routed_edges[:2]
        assert from_left.points[1][0] + 10 == outer.x
        assert from_right.points[1][0] - 10 == inner.x2

    def test_tall_stacks_of_bars_stay_clear_of_their_surroundings(self) -> None:
        calls = 25 * "  - {from: a, to: b}\n  - {from: a, to: c}\n"
        replies = 25 * "  - {from: c, to: a, type: reply}\n"
        replies += 25 * "  - {from: b, to: a, type: reply}\n"
        result = _render(_sequence(calls + replies))
        parts = _parts(result)

        assert result.ok
        rightmost = {
            node: max(bar.x2 for name, bar in parts.bars if name == node)
            for node in "bc"
        }
        assert rightmost["b"] < parts.lifelines["c"].x - 5
        width = float(ElementTree.fromstring(result.svg).get("width") or 0)
        assert rightmost["c"] < width


class TestReplies:
    @pytest.mark.parametrize(
        "edges",
        [
            pytest.param(
                "  - {from: a, to: a, label: work}\n"
                "  - {from: a, to: a, type: reply, label: done}\n",
                id="own-work",
            ),
            pytest.param(
                "  - {block: loop, label: two jobs, edges: [{from: a, to: b}]}\n"
                + 2 * "  - {from: b, to: a, type: reply}\n",
                id="calls-made-in-a-loop",
            ),
            pytest.param(
                "  - {from: a, to: b}\n"
                "  - {block: opt, label: x, edges: [{from: b, to: a, type: reply}]}\n"
                "  - {from: b, to: a, type: reply}\n",
                id="early-answer",
            ),
        ],
    )
    def test_valid_replies_are_accepted(self, edges: str) -> None:
        assert _codes(_sequence(edges)) == []


class TestChecks:
    @pytest.mark.parametrize(
        ("edges", "code"),
        [
            ("  - {from: b, to: a, type: reply}\n", "sequence/reply-without-call"),
            (
                "  - {from: a, to: b, type: async}\n  - {from: b, to: a, type: reply}\n",
                "sequence/reply-without-call",
            ),
            (
                "  - {from: a, to: b}\n" + 2 * "  - {from: b, to: a, type: reply}\n",
                "sequence/reply-without-call",
            ),
            (
                "  - {block: opt, edges: [{from: a, to: b}]}\n",
                "sequence/unlabelled-section",
            ),
            (
                "  - block: alt\n    sections:\n"
                + 2 * "      - {label: paid, edges: [{from: a, to: b}]}\n",
                "sequence/duplicate-section",
            ),
        ],
    )
    def test_broken_logic_blocks_delivery(self, edges: str, code: str) -> None:
        result = _render(_sequence(edges))

        assert [d.code for d in result.errors] == [code]

    def test_parallel_sections_need_no_label(self) -> None:
        assert (
            _codes(
                _sequence(
                    "  - block: par\n"
                    "    sections:\n"
                    "      - {edges: [{from: a, to: b}]}\n"
                    "      - {edges: [{from: a, to: c}]}\n"
                )
            )
            == []
        )

    @pytest.mark.parametrize(
        ("spec_text", "code"),
        [
            (_sequence("  - {block: maybe, edges: []}\n"), "spec/invalid-block"),
            (_sequence("  - {block: opt, label: x}\n"), "spec/invalid-block"),
            (
                _sequence("  - {block: opt, when: x, edges: [{from: a, to: b}]}\n"),
                "spec/invalid-block",
            ),
            (
                _sequence("  - {block: opt, label: [], edges: [{from: a, to: b}]}\n"),
                "spec/invalid-block",
            ),
            (
                _sequence(
                    "  - block: alt\n"
                    "    sections: [{label: x, edges: [{from: a, to: b}]}]\n"
                ),
                "spec/invalid-block",
            ),
            (
                _sequence("  - &again {block: loop, label: x, edges: [*again]}\n"),
                "spec/invalid-block",
            ),
            (_sequence("  - a to b\n"), "spec/invalid-edge"),
            (
                """type: sequence\nzones: [{id: "b'x'"}]
nodes: [{id: a, zone: "b'x'"}, {id: b, zone: !!binary eA==}]""",
                "spec/unknown-zone",
            ),
            (_sequence("  - {from: [a], to: b}\n"), "spec/unknown-edge-node"),
            (_sequence('  - {from: a, to: b, label: "\\a"}\n'), "spec/invalid-yaml"),
            ("type: sequence\nnodes: [{id: }, {id: b}]\n", "spec/node-missing-id"),
            ("type: sequence\nnodes: [{id: [a]}]\n", "spec/node-missing-id"),
            ("type: sequence\nnodes: [id]\n", "spec/invalid-entries"),
            ("[" * 3000, "spec/invalid-yaml"),
            (
                _sequence("  - {from: a, to: b, type: event}\n"),
                "spec/invalid-edge-type",
            ),
            (_sequence("  - {from: a, to: b, to_count: 1}\n"), "spec/undrawn-field"),
            (
                "direction: TB\n" + _sequence("  - {from: a, to: b}\n"),
                "spec/undrawn-field",
            ),
            (
                "nodes: [{id: a}]\nedges: [{block: opt, label: x, edges: [{from: a, to: a}]}]\n",
                "spec/invalid-block",
            ),
            (
                "nodes: [{id: a}]\nedges: [{from: a, to: a, type: reply}]\n",
                "spec/invalid-edge-type",
            ),
        ],
    )
    def test_undrawable_spec_is_refused_with_a_fix(
        self, spec_text: str, code: str
    ) -> None:
        with pytest.raises(SpecError) as caught:
            load_spec(spec_text)

        assert caught.value.diagnostic.code == code
        assert caught.value.diagnostic.supported_fixes
        json.dumps(caught.value.diagnostic.to_dict())


class TestOutput:
    def test_repeated_messages_get_their_own_svg_group(self) -> None:
        root = ElementTree.fromstring(_render(CHECKOUT).svg)
        ids = [element.get("id") for element in root.iter() if element.get("id")]

        assert len(ids) == len(set(ids))
        assert sum(name.startswith("message-") for name in ids if name) == 9

    def test_quote_in_an_id_keeps_the_svg_readable(self) -> None:
        result = _render("type: sequence\ndirection:\nnodes: [{id: 'x\"y'}]\n")

        assert (
            ElementTree.fromstring(result.svg).find(".//*[@id='node-x\"y']") is not None
        )

    def test_drawio_places_every_part_where_the_svg_has_it(self) -> None:
        spec = load_spec(CHECKOUT)
        result = render(spec, _no_icons)
        root = ElementTree.fromstring(emit_drawio(spec, result))
        cells = {cell.get("id") or "": cell for cell in root.iter("mxCell")}

        def box(cell_id: str) -> Box:
            cell = cells[cell_id]
            geometry = cell.find("mxGeometry")
            assert geometry is not None
            x, y, w, h = (
                float(geometry.get(key) or 0) for key in ("x", "y", "width", "height")
            )
            parent = cell.get("parent") or "1"
            if parent == "1":
                return Box(x, y, w, h)
            outer = box(parent)
            return Box(outer.x + x, outer.y + y, w, h)

        assert len(cells) == len(list(root.iter("mxCell")))
        parts = _parts(result)
        for node in spec.nodes:
            cell, line = box(f"node-{node.id}"), parts.lifelines[node.id]
            assert cell.x + cell.w / 2 == pytest.approx(line.x)
            assert cell.y2 == pytest.approx(line.y2)
        drawn = sorted(
            (round(bar.x), round(bar.y), round(bar.y2))
            for bar in (box(name) for name in cells if name.startswith("activation-"))
        )
        assert drawn == sorted(
            (round(bar.x), round(bar.y), round(bar.y2)) for _, bar in parts.bars
        )
        for number, frame in enumerate(parts.frames, start=1):
            assert box(f"block-{number}") == frame.box
        for index, routed in enumerate(result.routed_edges):
            edge = cells[f"edge-{routed.edge.id}-{index}"]
            style = dict(
                part.split("=", 1)
                for part in (edge.get("style") or "").split(";")
                if "=" in part
            )
            ends = ((routed.edge.src, "exit", 0), (routed.edge.dst, "entry", -1))
            for node_id, prefix, end in ends:
                cell = box(f"node-{node_id}")
                y = cell.y + float(style[f"{prefix}Y"]) * cell.h
                assert y == pytest.approx(routed.points[end][1], abs=0.01)

    def test_receipt_counts_the_sequence_check_and_reports_frames(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        path = tmp_path / "spec.yaml"
        path.write_text(CHECKOUT)

        assert commands.main(["validate", str(path), "--layout-json"]) == 0

        receipt = json.loads(capsys.readouterr().out)
        assert receipt["validation"]["checks_total"] == 12
        frames = receipt["layout"]["sequence"]["frames"]
        assert [frame["block"] for frame in frames] == ["loop", "alt", "opt"]


class TestCompare:
    def _changes(self, base: str, head: str) -> dict[str, tuple[object, object]]:
        edges = compare_specs(load_spec(base), load_spec(head))["edges"]
        return {
            str(edge["id"]): (edge["status"], edge["changed_fields"])
            for edge in edges
            if edge["status"] != ["unchanged"]
        }

    def test_moved_message_is_reported_once(self) -> None:
        rows = [f"  - {{id: m{i}, from: a, to: b}}\n" for i in range(4)]
        moved = [rows[1], rows[2], rows[3], rows[0]]

        assert self._changes(_sequence("".join(rows)), _sequence("".join(moved))) == {
            "m0": (["reordered"], [{"path": "/after", "base": None, "head": "m3"}])
        }

    def test_fewest_possible_messages_are_reported_as_moved(self) -> None:
        base, head = (
            _sequence("".join(f"  - {{id: m{i}, from: a, to: b}}\n" for i in order))
            for order in ("0123", "1320")
        )

        assert len(self._changes(base, head)) == 2

    @pytest.mark.parametrize(
        ("label", "names"),
        [
            ("", ("par [section 2]", "par [section 1]")),
            ("worker", ("par [worker] #2", "par [worker]")),
        ],
    )
    def test_message_moved_between_look_alike_branches_is_changed(
        self, label: str, names: tuple[str, str]
    ) -> None:
        def parallel(*branches: str) -> str:
            sections = "".join(
                f"      - label: {label}\n        edges:\n"
                + "".join(f"          - {{id: {m}, from: a, to: b}}\n" for m in branch)
                for branch in branches
            )
            return _sequence(f"  - block: par\n    sections:\n{sections}")

        changes = self._changes(parallel("x", "y", "z"), parallel("xy", "z"))

        assert changes["y"] == (
            ["changed"],
            [{"path": "/block", "base": names[0], "head": names[1]}],
        )

    def test_added_message_does_not_reorder_the_rest(self) -> None:
        rows = [f"  - {{id: m{i}, from: a, to: b}}\n" for i in range(3)]

        changes = self._changes(_sequence("".join(rows[1:])), _sequence("".join(rows)))

        assert {name: status for name, (status, _) in changes.items()} == {
            "m0": ["added"]
        }

    def test_condition_of_a_message_is_compared(self) -> None:
        message = "{id: m, from: a, to: b}"
        plain = _sequence(f"  - {message}\n")
        framed = _sequence(f"  - {{block: opt, label: paid, edges: [{message}]}}\n")

        assert self._changes(plain, framed) == {
            "m": (["changed"], [{"path": "/block", "base": "", "head": "opt [paid]"}])
        }
