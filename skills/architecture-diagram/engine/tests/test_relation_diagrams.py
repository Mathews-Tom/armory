"""Tests for entity-relationship and class diagrams."""

from __future__ import annotations

import json
from itertools import pairwise
from pathlib import Path
from xml.etree import ElementTree

import pytest

from engine import commands
from engine.compare import compare_specs
from engine.connectors import end_lengths
from engine.drawio import emit_drawio
from engine.icons import IconRef
from engine.layout import Box, text_width
from engine.pipeline import RenderResult, render
from engine.routing import (
    RoutedEdge,
    count_boxes,
    edge_text_box,
    ending_boxes,
    segment_box,
)
from engine.shapes import TABLE_ROW_FONT_SIZE
from engine.spec import SpecError, load_spec

SHOP = """
type: erd
nodes:
  - id: customers
    fields:
      - {name: id, type: uuid, key: pk}
      - {name: email, type: text, key: uk}
  - id: orders
    fields:
      - {name: id, type: uuid, key: pk}
      - {name: customer_id, type: uuid, key: fk, references: customers.id}
  - id: items
    fields:
      - {name: order_id, type: uuid, key: [pk, fk], references: orders.id}
      - {name: quantity, type: integer}
edges:
  - {id: places, from: customers, to: orders, label: places, from_count: 1, to_count: 0..*}
  - {id: holds, from: orders, to: items, label: holds, from_count: 1, to_count: 1..*}
"""

PAYMENTS = """
type: class
nodes:
  - {id: order, label: Order, attributes: ["-id: UUID"], methods: ["+total(): Money"]}
  - {id: line, label: OrderLine, attributes: ["+quantity: int"]}
  - {id: method, label: PaymentMethod, shape: interface, methods: ["+charge(): Receipt"]}
  - {id: base, label: BaseMethod, shape: abstract}
  - {id: card, label: CardPayment}
  - {id: status, label: Status, shape: enum, attributes: [DRAFT, PAID]}
edges:
  - {from: order, to: line, type: composition, from_count: 1, to_count: 1..*}
  - {from: order, to: method, type: dependency, label: pays with}
  - {from: base, to: method, type: realization}
  - {from: card, to: base, type: inheritance}
  - {from: order, to: status, label: state}
"""


def _no_icons(provider: str, service_slug: str) -> IconRef | None:
    raise AssertionError(f"looked up an icon: {provider}/{service_slug}")


def _render(spec_text: str) -> RenderResult:
    return render(load_spec(spec_text), _no_icons, "showcase")


def _codes(spec_text: str) -> list[str]:
    return [diagnostic.code for diagnostic in _render(spec_text).diagnostics]


def _group(svg: str, group_id: str) -> ElementTree.Element:
    group = ElementTree.fromstring(svg).find(f".//*[@id='{group_id}']")
    assert group is not None
    return group


def _cells(spec_text: str) -> dict[str, ElementTree.Element]:
    spec = load_spec(spec_text)
    root = ElementTree.fromstring(emit_drawio(spec, render(spec, _no_icons)))
    return {cell.get("id") or "": cell for cell in root.iter("mxCell")}


def _style(cell: ElementTree.Element) -> dict[str, str]:
    pairs = (part.partition("=") for part in (cell.get("style") or "").split(";"))
    return {key: value for key, _, value in pairs if key}


def _touches(box: Box, node: Box) -> bool:
    """Check that an ending reaches a node's edge without entering the node."""
    return node.gap_to(box) == 0 and not node.overlaps(box)


@pytest.mark.parametrize("direction", ["LR", "TB"])
@pytest.mark.parametrize("diagram", [SHOP, PAYMENTS])
def test_complete_diagram_passes_the_strictest_checks(
    diagram: str, direction: str
) -> None:
    assert _codes(f"direction: {direction}\n{diagram}") == []


class TestTables:
    def test_every_field_is_drawn_in_order(self) -> None:
        texts = [text for text in _group(_render(SHOP).svg, "node-items").itertext()]

        assert texts == [
            "items",
            "PK, FK",
            "order_id",
            "uuid",
            "quantity",
            "integer",
        ]

    def test_members_and_kind_of_a_class_are_drawn(self) -> None:
        svg = _render(PAYMENTS).svg

        assert list(_group(svg, "node-order").itertext()) == [
            "Order",
            "-id: UUID",
            "+total(): Money",
        ]
        assert next(_group(svg, "node-method").itertext()) == "«interface»"
        assert _group(svg, "node-base").find(".//*[@font-style='italic']") is not None

    def test_table_is_wide_enough_for_its_longest_row(self) -> None:
        name, column_type = "a_really_long_column_name" * 2, "numeric(10,2) not null"
        result = _render(
            "type: erd\nnodes:\n"
            f"  - {{id: a, fields: [{{name: {name}, type: '{column_type}', key: pk}}]}}\n"
        )
        needed = text_width(name, TABLE_ROW_FONT_SIZE)
        needed += text_width(column_type, TABLE_ROW_FONT_SIZE)

        assert result.node_boxes["a"].w > needed

    def test_unquoted_yaml_values_stay_text(self) -> None:
        spec = load_spec(
            "type: erd\nnodes: [{id: a, fields: [{name: on, type: 1}, {name: no}]}]\n"
        )

        assert [(f.name, f.type) for f in spec.nodes[0].fields] == [
            ("on", "1"),
            ("no", ""),
        ]

    def test_wide_capitals_stay_out_of_the_type_column(self) -> None:
        name = "MMMMWWWW_COMMUNICATION_MEMO"
        svg = _render(
            f"type: erd\nnodes: [{{id: a, fields: [{{name: {name}, type: text}}]}}]\n"
        ).svg
        x = {
            cell.text: float(cell.get("x") or 0)
            for cell in _group(svg, "node-a").iter()
            if cell.text
        }
        wide = sum(name.count(letter) for letter in "WM")
        drawn = text_width(name, TABLE_ROW_FONT_SIZE) + wide * TABLE_ROW_FONT_SIZE * 0.1

        assert x["text"] - x[name] > drawn


class TestLineEndings:
    @pytest.mark.parametrize("direction", ["LR", "TB"])
    @pytest.mark.parametrize(
        "count,glyph",
        [
            ("1", "one"),
            ("0..1", "zero-or-one"),
            ("1..*", "one-or-more"),
            ("0..*", "zero-or-more"),
        ],
    )
    def test_each_count_marks_its_own_end(
        self, count: str, glyph: str, direction: str
    ) -> None:
        other = "0..1" if count == "1" else "1"
        result = _render(
            f"type: erd\ndirection: {direction}\nnodes: [{{id: a}}, {{id: b}}]\n"
            f"edges: [{{from: a, to: b, from_count: {other}, to_count: {count}}}]\n"
        )
        path = _group(result.svg, "edge-a-b").find(".//*[@marker-end]")
        assert path is not None

        assert path.get("marker-end") == f"url(#end-{glyph})"
        assert path.get("marker-start") != path.get("marker-end")
        start, end = ending_boxes(result.routed_edges[0])
        assert _touches(start, result.node_boxes["a"])
        assert _touches(end, result.node_boxes["b"])

    @pytest.mark.parametrize("direction", ["LR", "TB"])
    def test_parent_comes_first_and_gets_the_triangle(self, direction: str) -> None:
        result = _render(f"direction: {direction}\n{PAYMENTS}")
        boxes, axis = result.node_boxes, "x" if direction == "LR" else "y"
        inherits = next(r for r in result.routed_edges if r.edge.type == "inheritance")
        (triangle,) = ending_boxes(inherits)

        assert getattr(boxes["method"], axis) < getattr(boxes["base"], axis)
        assert getattr(boxes["base"], axis) < getattr(boxes["card"], axis)
        assert _touches(triangle, boxes["base"])

    @pytest.mark.parametrize("direction", ["LR", "TB"])
    @pytest.mark.parametrize(
        "other",
        [
            "{from: child, to: parent, type: aggregation, to_count: 0..*}",
            "{from: child, to: helper}\n  - {from: helper, to: parent}",
        ],
    )
    def test_parent_stays_first_whatever_else_the_child_uses(
        self, other: str, direction: str
    ) -> None:
        result = _render(
            f"type: class\ndirection: {direction}\n"
            "nodes: [{id: client}, {id: child}, {id: helper}, "
            "{id: parent, shape: interface}]\n"
            "edges:\n  - {from: client, to: child}\n"
            f"  - {{from: child, to: parent, type: realization}}\n  - {other}\n"
        )
        boxes, axis = result.node_boxes, "x" if direction == "LR" else "y"

        assert getattr(boxes["parent"], axis) < getattr(boxes["child"], axis)
        for routed in result.routed_edges:
            for ending in ending_boxes(routed):
                at_whole = routed.edge.type == "aggregation"
                node = routed.edge.src if at_whole else routed.edge.dst
                assert _touches(ending, boxes[node])
        assert result.diagnostics == []

    def test_the_diamond_is_at_the_whole(self) -> None:
        result = _render(PAYMENTS)
        (diamond,) = ending_boxes(result.routed_edges[0])

        assert _touches(diamond, result.node_boxes["order"])

    def test_self_reference_marks_the_right_ends(self) -> None:
        result = _render(
            "type: erd\nnodes: [{id: a}]\n"
            "edges: [{from: a, to: a, from_count: 0..1, to_count: 0..*}]\n"
        )
        box = result.node_boxes["a"]
        start, end = ending_boxes(result.routed_edges[0])

        assert _touches(start, box) and _touches(end, box)
        assert result.routed_edges[0].points[0][0] > box.x2
        assert result.routed_edges[0].points[-1][0] < box.x

    def test_tables_without_fields_keep_their_lines_straight(self) -> None:
        counts = "from_count: 1, to_count: 0..*"

        assert (
            _codes(
                "type: erd\nnodes: [{id: a}, {id: b}, {id: c}]\nedges:\n"
                f"  - {{from: a, to: b, {counts}}}\n"
                f"  - {{from: b, to: c, {counts}}}\n"
                f"  - {{from: a, to: c, {counts}}}\n"
            )
            == []
        )

    @pytest.mark.parametrize("direction", ["LR", "TB"])
    def test_many_endings_on_one_table_stay_apart(self, direction: str) -> None:
        result = _render(
            f"type: erd\ndirection: {direction}\nnodes:\n  - {{id: hub}}\n"
            + "".join(f"  - {{id: t{i}}}\n" for i in range(8))
            + "edges:\n"
            + "".join(
                f"  - {{from: t{i}, to: hub, from_count: 1, to_count: 0..*}}\n"
                for i in range(8)
            )
        )
        endings = [ending_boxes(routed)[1] for routed in result.routed_edges]

        assert result.diagnostics == []
        assert not any(
            one.overlaps(other)
            for i, one in enumerate(endings)
            for other in endings[i + 1 :]
        )


class TestWrittenCounts:
    def _near(self, box: Box, node: Box) -> bool:
        return node.gap_to(box) < 25 and not node.overlaps(box)

    @pytest.mark.parametrize("direction", ["LR", "TB"])
    def test_counts_sit_beside_their_own_node(self, direction: str) -> None:
        result = _render(f"direction: {direction}\n{PAYMENTS}")
        contains = result.routed_edges[0]
        (whole, whole_box), (part, part_box) = count_boxes(contains)

        assert (whole, part) == ("1", "1..*")
        assert self._near(whole_box, result.node_boxes["order"])
        assert self._near(part_box, result.node_boxes["line"])
        assert not any(box.overlaps(whole_box) for box in ending_boxes(contains))

    def test_a_count_does_not_cross_its_zones_border(self) -> None:
        spec = (
            "type: class\ndirection: LR\nzones: [{id: z}]\n"
            "nodes: [{id: a, zone: z}, {id: b}]\n"
            "edges: [{from: a, to: b, from_count: 10..12}]\n"
        )

        assert _codes(spec) == []

    def test_a_count_cannot_be_read_as_the_next_lines(self) -> None:
        result = _render(
            "type: class\n"
            "nodes: [{id: order}, {id: invoice}, {id: customer}, {id: note}]\n"
            "edges:\n"
            "  - {from: order, to: invoice, from_count: 2..5}\n"
            "  - {from: order, to: customer, from_count: 0..*}\n"
            "  - {from: order, to: note}\n"
        )

        def distance(box: Box, routed: RoutedEdge) -> float:
            return min(
                box.gap_to(segment_box(start, end))
                for start, end in pairwise(routed.points)
            )

        for routed in result.routed_edges:
            for _, box in count_boxes(routed):
                own = distance(box, routed)
                others = [r for r in result.routed_edges if r is not routed]
                assert all(distance(box, other) >= 2 * own for other in others)

    def test_relationship_counts_are_marks_not_text(self) -> None:
        assert "0..*" not in "".join(
            ElementTree.fromstring(_render(SHOP).svg).itertext()
        )


class TestRelationLogic:
    @pytest.mark.parametrize(
        ("old", "new", "code"),
        [
            (", from_count: 1, to_count: 0..*", ", from_count: 1", "missing-count"),
            ("references: customers.id", "references: customers.key", "unknown-reference"),
            ("references: customers.id", "references: clients.id", "unknown-reference"),
            ("references: orders.id", "references: customers.id", "unlinked-reference"),
            ("from_count: 1, to_count: 0..*", "from_count: 1..*, to_count: 0..*", "count-contradicts-key"),
        ],
    )  # fmt: skip
    def test_schema_mistakes_block(self, old: str, new: str, code: str) -> None:
        assert old in SHOP

        assert _codes(SHOP.replace(old, new, 1)) == [f"relation/{code}"]

    def test_reference_accepts_a_line_drawn_the_other_way(self) -> None:
        turned = SHOP.replace(
            "from: customers, to: orders, label: places, from_count: 1, to_count: 0..*",
            "from: orders, to: customers, label: placed by, from_count: 0..*, to_count: 1",
        )

        assert turned != SHOP
        assert _codes(turned) == []

    def test_self_reference_needs_one_single_end(self) -> None:
        tree = (
            "type: erd\nnodes:\n  - id: a\n    fields:\n"
            "      - {name: id, key: pk}\n"
            "      - {name: parent_id, key: fk, references: a.id}\n"
            "edges: [{from: a, to: a, from_count: 0..1, to_count: 0..*}]\n"
        )

        assert _codes(tree) == []
        assert _codes(tree.replace("0..1", "0..*")) == [
            "relation/count-contradicts-key"
        ]

    @pytest.mark.parametrize(
        ("old", "new", "codes"),
        [
            ("type: realization", "type: inheritance", ["wrong-parent-line"]),
            (
                "{from: card, to: base, type: inheritance}",
                "{from: card, to: base, type: realization}",
                ["wrong-parent-line"],
            ),
            (
                "to: base, type: inheritance}",
                "to: base, type: inheritance, to_count: 1}",
                ["count-on-parent"],
            ),
        ],
    )
    def test_class_mistakes_block(self, old: str, new: str, codes: list[str]) -> None:
        assert old in PAYMENTS

        assert _codes(PAYMENTS.replace(old, new, 1)) == [f"relation/{c}" for c in codes]

    def test_inheritance_loop_names_only_its_members(self) -> None:
        spec = (
            "type: class\nnodes: [{id: a}, {id: b}, {id: c}]\nedges:\n"
            "  - {from: a, to: b, type: inheritance}\n"
            "  - {from: b, to: a, type: inheritance}\n"
            "  - {from: c, to: a, type: inheritance}\n"
        )
        findings = [
            d for d in _render(spec).diagnostics if d.code.startswith("relation/")
        ]

        assert [(d.code, d.subject) for d in findings] == [
            ("relation/inheritance-loop", {"nodes": ["a", "b"]})
        ]

    @pytest.mark.parametrize("diagram", ["erd", "class"])
    def test_receipt_counts_the_relation_check(
        self, diagram: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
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
        ("nodes: [{id: a, fields: [{name: id}]}]\n", "spec/undrawn-field"),
        ("type: erd\nnodes: [{id: a, methods: [run]}]\n", "spec/undrawn-field"),
        ("type: class\nnodes: [{id: a, fields: [{name: id}]}]\n", "spec/undrawn-field"),
        ("type: erd\nnodes: [{id: a, fields: [id]}]\n", "spec/invalid-member"),
        ("type: erd\nnodes: [{id: a, fields: {name: id}}]\n", "spec/invalid-member"),
        (
            "type: erd\nnodes: [{id: a, fields: [{name: id, nullable: true}]}]\n",
            "spec/invalid-member",
        ),
        (
            "type: erd\nnodes: [{id: a, fields: [{name: id, key: primary}]}]\n",
            "spec/invalid-member",
        ),
        (
            "type: erd\nnodes: [{id: a, fields: [{name: id}, {name: id}]}]\n",
            "spec/invalid-member",
        ),
        (
            "type: erd\nnodes: [{id: a, fields: [{name: id, references: b}]}]\n",
            "spec/invalid-member",
        ),
        (
            "type: class\nnodes:\n  - id: a\n    attributes:\n      - +id: UUID\n",
            "spec/invalid-member",
        ),
        (
            "type: erd\nnodes: [{id: a}]\nedges: [{from: a, to: a, to_count: many}]\n",
            "spec/invalid-count",
        ),
        (
            "type: class\nnodes: [{id: a}]\nedges: [{from: a, to: a, to_count: 1..}]\n",
            "spec/invalid-count",
        ),
        (
            "type: class\nnodes: [{id: a}]\nedges: [{from: a, to: a, to_count: 5..2}]\n",
            "spec/invalid-count",
        ),
        ("type: erd\nnodes: [{id: a, fields: 0}]\n", "spec/invalid-member"),
        *(
            (
                f"type: erd\nnodes: [{{id: a, fields: [{{{field}}}]}}]\n",
                "spec/invalid-member",
            )
            for field in (
                "name: [id]",
                "name: []",
                "name: id, type: []",
                "name: id, references: {}",
                "name: id, key: 0",
            )
        ),
        (
            f"type: class\nnodes: [{{id: a}}]\nedges: [{{from: a, to: a, to_count: '1..{'9' * 5000}'}}]\n",
            "spec/invalid-count",
        ),
        ("type: erd\nnodes: [{id: a, fields: [{name: ' '}]}]\n", "spec/invalid-member"),
        (
            "nodes: [{id: a}]\nedges: [{from: a, to: a, type: inheritance}]\n",
            "spec/invalid-edge-type",
        ),
        (
            "nodes: [{id: a}]\nedges: [{from: a, to: a, to_count: 1}]\n",
            "spec/undrawn-field",
        ),
        (
            "type: class\nnodes: [{id: a}]\nedges: [{from: a, to: a, type: extends}]\n",
            "spec/invalid-edge-type",
        ),
    ],
)
def test_unreadable_specs_are_refused(spec_text: str, code: str) -> None:
    with pytest.raises(SpecError) as raised:
        load_spec(spec_text)

    assert raised.value.diagnostic.code == code


@pytest.mark.parametrize("members", ["&loop [*loop]", "[.nan]"])
def test_unprintable_values_still_produce_a_receipt(
    members: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "spec.yaml"
    path.write_text(
        f"type: erd\nnodes: [{{id: a, fields: {members}}}]\n", encoding="utf-8"
    )

    assert commands.main(["validate", str(path), "--json"]) == 1
    printed = capsys.readouterr().out
    assert json.loads(printed)["diagnostics"][0]["code"] == "spec/invalid-member"
    assert "NaN" not in printed


@pytest.mark.parametrize("diagram", ["architecture", "erd"])
def test_badge_of_an_unlabelled_line_stays_beside_it(diagram: str) -> None:
    counts = ", from_count: 1, to_count: 1" if diagram == "erd" else ""
    spec = load_spec(
        f"type: {diagram}\n"
        f"sources: [{{id: s, revision: {'a' * 40}, path: x.py, lines: [1, 2]}}]\n"
        "nodes: [{id: a}, {id: b}]\n"
        f"edges: [{{from: a, to: b, sources: [s]{counts}}}]\n"
    )
    routed = render(spec, _no_icons, source_badges=True).routed_edges[0]
    badge = edge_text_box(routed)
    assert badge is not None

    assert badge.gap_to(segment_box(routed.points[0], routed.points[-1])) < 10


class TestDrawio:
    def test_small_header_text_keeps_the_size_it_was_measured_at(self) -> None:
        cells = _cells("type: class\nnodes: [{id: a, shape: enum, sublabel: v2}]\n")
        value = cells["node-a"].get("value") or ""

        assert value.count("font-size: 10.5px") == 2

    def test_fields_are_rows_of_a_native_list(self) -> None:
        cells = _cells(SHOP)
        entity, row = cells["node-items"], cells["row-items-0"]
        geometry = row.find("mxGeometry")
        assert geometry is not None

        assert "swimlane;" in (entity.get("style") or "")
        assert row.get("parent") == "node-items"
        assert row.get("value") == (
            '<b>PK, FK</b>&nbsp;&nbsp;order_id&nbsp;&nbsp;<font color="#6B7280">uuid</font>'
        )
        assert geometry.get("y") == _style(entity)["startSize"]

    def test_rows_stay_inside_when_source_badges_are_off(self) -> None:
        cells = _cells(
            f"type: erd\nsources: [{{id: s, revision: {'a' * 40}, path: x, lines: [1, 1]}}]\n"
            "nodes: [{id: a, sources: [s], fields: [{name: id}]}]\n"
        )
        table, row = (cells[name].find("mxGeometry") for name in ("node-a", "row-a-0"))
        assert table is not None and row is not None

        bottom = float(row.attrib["y"]) + float(row.attrib["height"])
        assert bottom == float(table.attrib["height"])

    def test_counts_become_crows_feet_at_the_same_ends(self) -> None:
        style = _style(_cells(SHOP)["edge-places-0"])

        assert style["startArrow"] == "ERmandOne"
        assert style["endArrow"] == "ERzeroToMany"

    def test_class_lines_keep_their_meaning(self) -> None:
        cells = _cells(PAYMENTS)
        whole = _style(cells["edge-order-to-line-0"])
        realization = _style(cells["edge-base-to-method-2"])

        assert (whole["startArrow"], whole["startFill"]) == ("diamondThin", "1")
        assert whole["endArrow"] == "none"
        assert (realization["endArrow"], realization["endFill"]) == ("block", "0")
        assert realization["dashed"] == "1"
        assert cells["from-count-order-to-line-0"].get("value") == "1"
        assert cells["to-count-order-to-line-0"].get("value") == "1..*"

    def test_lines_end_on_the_table_edge(self) -> None:
        for name in ("places", "holds"):
            cells = _cells(SHOP)
            style = next(
                _style(cell)
                for key, cell in cells.items()
                if key.startswith(f"edge-{name}")
            )

            assert (float(style["exitX"]), float(style["entryX"])) == (1, 0)

    def test_member_text_is_escaped(self) -> None:
        cells = _cells(
            'type: class\nnodes: [{id: a, attributes: ["-lines: List<Line>"]}]\n'
        )

        assert cells["row-a-0"].get("value") == "-lines: List&lt;Line&gt;"


def test_compare_reports_changed_fields_and_counts() -> None:
    head = SHOP.replace("type: integer", "type: bigint").replace("1..*", "0..*")

    comparison = compare_specs(load_spec(SHOP), load_spec(head))
    items = next(node for node in comparison["nodes"] if node["id"] == "items")
    holds = next(edge for edge in comparison["edges"] if edge["id"] == "holds")

    assert '"bigint"' in json.dumps(items["changed_fields"])
    assert holds["changed_fields"] == [
        {"path": "/to_count", "base": "1..*", "head": "0..*"}
    ]


def test_plain_arrows_need_no_ending_room() -> None:
    spec = load_spec("nodes: [{id: a}, {id: b}]\nedges: [{from: a, to: b}]\n")

    assert end_lengths(spec.edges[0]) == (0, 6)
    assert ending_boxes(render(spec, _no_icons).routed_edges[0]) == []
