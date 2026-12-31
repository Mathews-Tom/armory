"""Tests for architecture-diagram engine modules."""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path
import xml.etree.ElementTree as ElementTree

import pytest

from engine import commands, fetch_icons, fetch_layout
from engine.diagnostics import (
    Diagnostic,
    apply_quality_profile,
    count_by_severity,
    suppress_derived,
)
from engine.geometry_checks import (
    check_ambiguous_corridors,
    check_edge_through_node,
    check_label_collisions,
    check_label_node_overlap,
    check_label_route_clearance,
    check_layout,
    check_proper_crossings,
    check_route_rhythm,
)
from engine.layout import (
    ICON,
    NODE_W,
    Box,
    box_evidence,
    icon_box,
    node_ink_boxes,
    text_width,
)
from engine.icons import (
    BundledGenericIconLookup,
    CacheIconLookup,
    CompositeIconLookup,
    IconRef,
)
from engine.model import Edge
from engine.receipts import RECEIPT_SCHEMA_VERSION, sha256
from engine.routing import (
    PortSide,
    RoutedEdge,
    edge_label_box,
    edge_text_box,
    segment_box,
    straighten_route,
)
from engine.spec import SpecError, load_spec
from engine.svg import check_editability
from engine.pipeline import render as do_render


def test_legacy_render_module_is_not_importable() -> None:
    """The decomposition has no renderer compatibility façade."""
    assert importlib.util.find_spec("engine.render") is None


def _icon_lookup(provider: str, service_slug: str) -> IconRef | None:
    if service_slug == "missing":
        return None
    return IconRef(
        view_box="0 0 100 100", body='<path d="M0,0 L100,100" fill="currentColor"/>'
    )


LINEAR_SPEC = """
title: Linear Flow
provider: aws
nodes:
  - id: a
    label: A
    service: svc-a
  - id: b
    label: B
    service: svc-b
  - id: c
    label: C
    service: svc-c
edges:
  - from: a
    to: b
  - from: b
    to: c
"""

LOOP_CLOSING_EDGE = "  - {from: reject, to: start}\n"
LOOP_SPEC = (
    """
direction: TB
nodes:
  - {id: start}
  - {id: check}
  - {id: review}
  - {id: approve}
  - {id: reject}
  - {id: refund}
edges:
  - {from: start, to: check}
  - {from: check, to: review}
  - {from: check, to: approve}
  - {from: review, to: reject}
  - {from: review, to: refund}
  - {from: approve, to: refund}
"""
    + LOOP_CLOSING_EDGE
)


def _svg_size(svg: str) -> tuple[str | None, str | None]:
    root = ElementTree.fromstring(svg)
    return root.get("width"), root.get("height")


ZONED_SPEC = """
title: Zoned
provider: aws
zones:
  - id: vpc
    label: VPC
nodes:
  - id: outside
    label: Outside
    service: svc
  - id: inside1
    label: Inside 1
    service: svc
    zone: vpc
  - id: inside2
    label: Inside 2
    service: svc
    zone: vpc
edges:
  - from: outside
    to: inside1
"""


class TestLoadSpec:
    def test_parses_minimal_spec(self) -> None:
        spec = load_spec(LINEAR_SPEC)
        assert spec.title == "Linear Flow"
        assert spec.direction == "LR"
        assert len(spec.nodes) == 3
        assert len(spec.edges) == 2

    def test_defaults_direction_to_lr(self) -> None:
        spec = load_spec("nodes:\n  - id: a\n")
        assert spec.direction == "LR"

    def test_direction_case_insensitive(self) -> None:
        spec = load_spec("direction: tb\nnodes:\n  - id: a\n")
        assert spec.direction == "TB"

    def test_no_nodes_raises(self) -> None:
        with pytest.raises(SpecError, match="no nodes"):
            load_spec("title: empty\n")

    def test_duplicate_node_id_raises(self) -> None:
        with pytest.raises(SpecError, match="duplicate"):
            load_spec("nodes:\n  - id: a\n  - id: a\n")

    def test_node_missing_id_raises(self) -> None:
        with pytest.raises(SpecError, match="missing id"):
            load_spec("nodes:\n  - label: no id\n")

    def test_edge_to_unknown_node_raises(self) -> None:
        with pytest.raises(SpecError, match="unknown node"):
            load_spec("nodes:\n  - id: a\nedges:\n  - from: a\n    to: ghost\n")

    def test_node_zone_reference_unknown_raises(self) -> None:
        with pytest.raises(SpecError, match="unknown zone"):
            load_spec("nodes:\n  - id: a\n    zone: ghost\n")

    def test_zone_parent_unknown_raises(self) -> None:
        spec_text = (
            "zones:\n  - id: z1\n    parent: ghost\nnodes:\n  - id: a\n    zone: z1\n"
        )
        with pytest.raises(SpecError, match="unknown parent"):
            load_spec(spec_text)

    def test_zone_self_parent_raises(self) -> None:
        spec_text = (
            "zones:\n  - id: z1\n    parent: z1\nnodes:\n  - id: a\n    zone: z1\n"
        )
        with pytest.raises(SpecError, match="own parent"):
            load_spec(spec_text)

    def test_label_defaults_to_id(self) -> None:
        spec = load_spec("nodes:\n  - id: my-node\n")
        assert spec.nodes[0].label == "my-node"

    def test_edge_type_defaults(self) -> None:
        spec = load_spec(
            "nodes:\n  - id: a\n  - id: b\nedges:\n  - from: a\n    to: b\n"
        )
        assert spec.edges[0].type == "default"


def _render_boxes(spec_text: str) -> dict[str, Box]:
    return do_render(load_spec(spec_text), _icon_lookup).node_boxes


class TestPlacement:
    def test_lr_flows_left_to_right(self) -> None:
        boxes = _render_boxes(LINEAR_SPEC)

        assert boxes["a"].x2 < boxes["b"].x and boxes["b"].x2 < boxes["c"].x

    def test_tb_flows_top_to_bottom(self) -> None:
        boxes = _render_boxes("direction: TB\n" + LINEAR_SPEC)

        assert boxes["a"].y2 < boxes["b"].y and boxes["b"].y2 < boxes["c"].y

    def test_loop_starts_at_its_first_authored_step(self) -> None:
        boxes = _render_boxes(LOOP_SPEC)

        assert boxes["start"].y == min(box.y for box in boxes.values())
        assert boxes["start"].y2 < boxes["check"].y
        assert boxes["check"].y2 < boxes["review"].y

    @pytest.mark.parametrize(
        ("spec_text", "first", "second"),
        [
            (
                (
                    "zones: [{id: vpc}]\n"
                    "nodes: [{id: app, zone: vpc}, {id: stripe}]\n"
                    "edges: [{from: app, to: stripe}, {from: stripe, to: app}]\n"
                ),
                "app",
                "stripe",
            ),
            (
                (
                    "zones: [{id: inner}, {id: edge}]\n"
                    "nodes: [{id: gw, zone: edge}, {id: svc, zone: inner}, {id: cdn, zone: edge}]\n"
                    "edges: [{from: gw, to: svc}, {from: svc, to: cdn}]\n"
                ),
                "gw",
                "svc",
            ),
        ],
    )
    def test_loop_through_a_zone_starts_where_it_was_authored(
        self, spec_text: str, first: str, second: str
    ) -> None:
        boxes = _render_boxes(spec_text)

        assert boxes[first].x2 < boxes[second].x

    def test_loop_does_not_inflate_the_canvas(self) -> None:
        looped = do_render(load_spec(LOOP_SPEC), _icon_lookup)
        without_loop = do_render(
            load_spec(LOOP_SPEC.replace(LOOP_CLOSING_EDGE, "")), _icon_lookup
        )

        looped_height = float(_svg_size(looped.svg)[1] or 0)
        assert looped_height < 1.2 * float(_svg_size(without_loop.svg)[1] or 0)

    @pytest.mark.parametrize("direction", ["LR", "TB"])
    def test_external_node_stays_outside_the_zone_its_peers_share(
        self, direction: str
    ) -> None:
        spec = load_spec(
            f"direction: {direction}\n"
            "zones:\n  - id: core\n"
            "nodes:\n"
            "  - id: web\n"
            "  - {id: api, zone: core}\n"
            "  - {id: worker, zone: core}\n"
            "  - {id: store, zone: core}\n"
            "  - id: carrier\n"
            "edges:\n"
            "  - {from: web, to: api, label: HTTPS}\n"
            "  - {from: api, to: worker, label: enqueue}\n"
            "  - {from: api, to: store, label: write}\n"
            "  - {from: worker, to: store, label: update}\n"
            "  - {from: worker, to: carrier, label: ship}\n"
        )

        result = do_render(spec, _icon_lookup, "showcase")

        core = result.zone_boxes["core"]
        assert [d.code for d in result.diagnostics] == []
        for outside in ("web", "carrier"):
            assert not core.overlaps(result.node_boxes[outside])
        for inside in ("api", "worker", "store"):
            box = result.node_boxes[inside]
            assert core.x < box.x and box.x2 < core.x2
            assert core.y < box.y and box.y2 < core.y2

    def test_nested_zone_is_drawn_inside_its_parent(self) -> None:
        spec = load_spec(
            "zones:\n  - id: outer\n  - {id: inner, parent: outer}\n"
            "nodes:\n  - {id: a, zone: inner}\n"
        )

        zones = do_render(spec, _icon_lookup).zone_boxes

        outer, inner = zones["outer"], zones["inner"]
        assert outer.x < inner.x and inner.x2 < outer.x2
        assert outer.y < inner.y and inner.y2 < outer.y2


class TestBox:
    def test_overlap_detection(self) -> None:
        a = Box(0, 0, 10, 10)
        b = Box(5, 5, 10, 10)
        c = Box(20, 20, 10, 10)
        assert a.overlaps(b)
        assert not a.overlaps(c)

    def test_touching_edges_do_not_overlap(self) -> None:
        a = Box(0, 0, 10, 10)
        b = Box(10, 0, 10, 10)
        assert not a.overlaps(b)


class TestRouting:
    @pytest.mark.parametrize("direction", ["LR", "TB"])
    def test_every_line_attaches_to_both_icons(self, direction: str) -> None:
        targets = "bcdef"
        spec = load_spec(
            f"direction: {direction}\n"
            "nodes:\n  - {id: a, sublabel: hub}\n"
            + "".join(f"  - id: {target}\n" for target in targets)
            + "edges:\n  - {from: a, to: a}\n"
            + "".join(f"  - {{from: a, to: {target}}}\n" for target in targets)
        )

        result = do_render(spec, _icon_lookup)

        axis = 0 if direction == "TB" else 1
        for routed in result.routed_edges:
            for node_id, point in (
                (routed.edge.src, routed.points[0]),
                (routed.edge.dst, routed.points[-1]),
            ):
                icon = icon_box(result.node_boxes[node_id])
                low = (icon.x, icon.y)[axis]
                assert low < point[axis] < low + ICON
        starts = [r.points[0][axis] for r in result.routed_edges]
        assert len(set(starts)) == len(starts)

    def test_same_spec_renders_byte_identically_across_runs(self) -> None:
        spec = load_spec(LOOP_SPEC)

        first = do_render(spec, _icon_lookup)
        second = do_render(spec, _icon_lookup)

        assert first.svg == second.svg

    def test_parallel_opposite_and_self_connections_stay_readable(self) -> None:
        spec = load_spec(
            "nodes:\n  - id: a\n  - id: b\n"
            "edges:\n"
            "  - {from: a, to: b, label: request}\n"
            "  - {from: a, to: b, label: telemetry}\n"
            "  - {from: b, to: a, label: push}\n"
            "  - {from: b, to: b, label: retry}\n"
        )

        result = do_render(spec, _icon_lookup, "showcase")

        assert [d.code for d in result.diagnostics] == []

    @pytest.mark.parametrize("direction", ["LR", "TB"])
    def test_loop_inside_a_zone_starts_where_the_flow_enters(
        self, direction: str
    ) -> None:
        boxes = _render_boxes(
            f"direction: {direction}\n"
            "zones: [{id: z}]\n"
            "nodes: [{id: a}, {id: idle, zone: z}, {id: busy, zone: z}]\n"
            "edges:\n"
            "  - {from: a, to: idle}\n"
            "  - {from: idle, to: busy}\n"
            "  - {from: busy, to: idle}\n"
        )
        axis = "x" if direction == "LR" else "y"

        assert getattr(boxes["idle"], axis) < getattr(boxes["busy"], axis)

    def test_parallel_lines_through_nested_groups_have_no_leftover_step(self) -> None:
        spec = load_spec(
            "direction: TB\n"
            "zones: [{id: z0}, {id: z1}]\n"
            "nodes:\n"
            "  - {id: n0, sublabel: sub, zone: z0}\n"
            "  - {id: n1, zone: z1}\n"
            "  - {id: n2, sublabel: sub, zone: z0}\n"
            "  - {id: n3, sublabel: sub, zone: z0}\n"
            "  - {id: n4}\n"
            "edges:\n"
            "  - {from: n1, to: n2}\n  - {from: n2, to: n4}\n"
            "  - {from: n2, to: n3}\n  - {from: n2, to: n3}\n"
            "  - {from: n0, to: n3, label: call}\n"
            "  - {from: n2, to: n3}\n  - {from: n2, to: n3, label: call}\n"
        )

        assert do_render(spec, _icon_lookup, "showcase").diagnostics == []


class TestStraightenRoute:
    ANYWHERE = PortSide(-1000, 1000, ())
    NOWHERE = PortSide(1, 0, ())

    def test_removes_a_step_too_short_to_read_as_a_turn(self) -> None:
        points = [(0.0, 0.0), (50.0, 0.0), (50.0, 6.0), (100.0, 6.0)]

        route = straighten_route(points, self.ANYWHERE, self.ANYWHERE, [])

        assert route == ((0, 6), (100, 6))

    def test_keeps_a_readable_step(self) -> None:
        points = [(0.0, 0.0), (50.0, 0.0), (50.0, 16.0), (100.0, 16.0)]

        assert straighten_route(points, self.ANYWHERE, self.ANYWHERE, []) == tuple(
            points
        )

    def test_moves_the_end_whose_new_position_is_free(self) -> None:
        points = [(0.0, 0.0), (50.0, 0.0), (50.0, 6.0), (100.0, 6.0)]
        start_crowded = PortSide(-1000, 1000, (14.0,))

        route = straighten_route(points, start_crowded, self.ANYWHERE, [])

        assert route == ((0, 0), (100, 0))

    def test_keeps_the_step_when_neither_end_can_move(self) -> None:
        points = [(0.0, 0.0), (50.0, 0.0), (50.0, 6.0), (100.0, 6.0)]

        assert straighten_route(points, self.NOWHERE, self.NOWHERE, []) == tuple(points)

    def test_keeps_the_step_that_separates_two_lines(self) -> None:
        points = [(0.0, 0.0), (0.0, 46.0), (90.0, 46.0), (90.0, 32.0), (200.0, 32.0)]
        points += [(200.0, 90.0)]
        other = [(0.0, 32.0), (60.0, 32.0)]

        crowded = straighten_route(points, self.ANYWHERE, self.ANYWHERE, [other])
        alone = straighten_route(points, self.ANYWHERE, self.ANYWHERE, [])

        assert crowded == ((0, 0), (0, 46), (200, 46), (200, 90))
        assert alone == ((0, 0), (0, 32), (200, 32), (200, 90))

    def test_a_line_already_close_in_one_place_is_not_covered_in_another(self) -> None:
        points = [(0.0, 0.0), (100.0, 0.0), (100.0, 14.0), (900.0, 14.0)]
        other = [(0.0, 8.0), (50.0, 8.0), (50.0, 30.0), (150.0, 30.0)]
        other += [(150.0, 1.0), (900.0, 1.0)]

        crowded = straighten_route(points, self.NOWHERE, self.ANYWHERE, [other])
        alone = straighten_route(points, self.NOWHERE, self.ANYWHERE, [])

        assert crowded == tuple(points)
        assert alone == ((0, 0), (900, 0))

    def test_absorbs_subpixel_slant(self) -> None:
        points = [(0.0, 0.0), (50.0, 0.0), (50.0, 40.0), (100.0, 41.0)]

        route = straighten_route(points, self.ANYWHERE, self.ANYWHERE, [])

        assert route == ((0, 0), (50, 0), (50, 41), (100, 41))


class TestLayoutEngineAvailability:
    SPEC = "nodes:\n  - id: a\n"

    def test_node_that_cannot_start_is_a_coded_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        broken = tmp_path / "node"
        broken.write_bytes(b"\x00not a program")
        broken.chmod(0o755)
        monkeypatch.setenv("PATH", str(tmp_path))

        assert self._code() == "engine/node-missing"

    def test_unreadable_engine_file_is_not_verified(self, tmp_path: Path) -> None:
        assert not fetch_layout.is_verified(tmp_path)

    def _code(self) -> str:
        with pytest.raises(SpecError) as raised:
            do_render(load_spec(self.SPEC), _icon_lookup)
        return raised.value.diagnostic.code

    def test_missing_node_is_coded(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PATH", "")

        assert self._code() == "engine/node-missing"

    def test_uninstalled_engine_names_the_install_command(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))

        with pytest.raises(SpecError) as raised:
            do_render(load_spec(self.SPEC), _icon_lookup)

        assert raised.value.diagnostic.code == "engine/not-installed"
        assert (
            fetch_layout.INSTALL_COMMAND in raised.value.diagnostic.supported_fixes[0]
        )

    def test_altered_engine_is_never_executed(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
        marker = tmp_path / "executed"
        bundle = fetch_layout.bundle_path()
        bundle.parent.mkdir(parents=True)
        bundle.write_text(f"require('fs').writeFileSync({str(marker)!r}, '')")

        assert self._code() == "engine/not-installed"
        assert not marker.exists()

    def test_download_with_a_wrong_digest_installs_nothing(
        self, tmp_path: Path
    ) -> None:
        target = tmp_path / "elk.bundled.js"

        with pytest.raises(fetch_layout.LayoutEngineDownloadError, match="digest"):
            fetch_layout.install(b"not the pinned archive", target)

        assert list(tmp_path.iterdir()) == []


class TestEdgeThroughNode:
    def _route(self) -> RoutedEdge:
        return RoutedEdge(
            edge=Edge("a", "b"),
            points=((0, 10), (40, 10)),
            label_pos=(0, 0),
        )

    def test_reports_unrelated_node_within_clearance(self) -> None:
        node_boxes = {
            "a": Box(-10, 0, 10, 20),
            "b": Box(40, 0, 10, 20),
            "c": Box(15, 5, 10, 10),
        }

        findings = check_edge_through_node(node_boxes, [self._route()])

        assert [d.code for d in findings] == ["composition/edge-through-node"]
        assert findings[0].subject == {"from": "a", "to": "b", "node": "c"}

    def test_clearance_boundary_and_endpoint_exemption(self) -> None:
        route = self._route()
        at_clearance = {
            "a": Box(-10, 0, 10, 20),
            "b": Box(40, 0, 10, 20),
            "c": Box(15, 12, 10, 10),
        }
        beyond_clearance = {
            "a": Box(-10, 0, 10, 20),
            "b": Box(40, 0, 10, 20),
            "c": Box(15, 12.01, 10, 10),
        }

        assert [d.code for d in check_edge_through_node(at_clearance, [route])] == [
            "composition/edge-through-node"
        ]
        assert check_edge_through_node(beyond_clearance, [route]) == []

    def test_quality_profiles_change_edge_through_node_severity(self) -> None:
        node_boxes = {
            "a": Box(-10, 0, 10, 20),
            "b": Box(40, 0, 10, 20),
            "c": Box(15, 5, 10, 10),
        }
        findings = check_edge_through_node(node_boxes, [self._route()])

        standard = apply_quality_profile(findings, "standard")
        showcase = apply_quality_profile(findings, "showcase")

        assert [d.severity for d in standard] == ["warning"]
        assert [d.severity for d in showcase] == ["error"]


class TestProperCrossing:
    def _crossing_routes(self) -> list[RoutedEdge]:
        return [
            RoutedEdge(Edge("a", "b"), ((0, 0), (20, 0)), (0, 0)),
            RoutedEdge(Edge("c", "d"), ((10, -10), (10, 10)), (0, 0)),
        ]

    def test_reports_interior_crossing_between_unrelated_edges(self) -> None:
        findings = check_proper_crossings(self._crossing_routes())

        assert [d.code for d in findings] == ["composition/proper-crossing"]
        assert findings[0].subject["edges"] == [
            {"from": "a", "to": "b"},
            {"from": "c", "to": "d"},
        ]

    def test_shared_endpoint_and_touch_are_exempt(self) -> None:
        shared_endpoint = [
            RoutedEdge(Edge("a", "b"), ((0, 0), (20, 0)), (0, 0)),
            RoutedEdge(Edge("b", "c"), ((20, -10), (20, 10)), (0, 0)),
        ]
        endpoint_touch = [
            RoutedEdge(Edge("a", "b"), ((0, 0), (20, 0)), (0, 0)),
            RoutedEdge(Edge("c", "d"), ((20, -10), (20, 10)), (0, 0)),
        ]

        assert check_proper_crossings(shared_endpoint) == []
        assert check_proper_crossings(endpoint_touch) == []

    def test_quality_profiles_change_crossing_severity(self) -> None:
        findings = check_proper_crossings(self._crossing_routes())

        standard = apply_quality_profile(findings, "standard")
        showcase = apply_quality_profile(findings, "showcase")

        assert [d.severity for d in standard] == ["warning"]
        assert [d.severity for d in showcase] == ["error"]


class TestAmbiguousCorridor:
    def _routes(self, second_start: float) -> list[RoutedEdge]:
        return [
            RoutedEdge(Edge("a", "b"), ((0, 0), (20, 0)), (0, 0)),
            RoutedEdge(Edge("c", "d"), ((second_start, 0), (30, 0)), (0, 0)),
        ]

    def test_reports_collinear_overlap_at_threshold(self) -> None:
        findings = check_ambiguous_corridors(self._routes(12))

        assert [d.code for d in findings] == ["composition/ambiguous-corridor"]
        assert findings[0].evidence["overlap"] == 8

    def test_shorter_overlap_and_shared_endpoint_are_exempt(self) -> None:
        shared_endpoint = [
            RoutedEdge(Edge("a", "b"), ((0, 0), (20, 0)), (0, 0)),
            RoutedEdge(Edge("b", "c"), ((12, 0), (30, 0)), (0, 0)),
        ]

        assert check_ambiguous_corridors(self._routes(12.01)) == []
        assert check_ambiguous_corridors(shared_endpoint) == []

    def test_quality_profiles_change_corridor_severity(self) -> None:
        findings = check_ambiguous_corridors(self._routes(12))

        standard = apply_quality_profile(findings, "standard")
        showcase = apply_quality_profile(findings, "showcase")

        assert [d.severity for d in standard] == ["warning"]
        assert [d.severity for d in showcase] == ["error"]


class TestLabelRouteClearance:
    def _routes(self, route_y: float) -> list[RoutedEdge]:
        return [
            RoutedEdge(Edge("a", "b", label="X"), ((0, -20), (20, -20)), (0, 10)),
            RoutedEdge(Edge("c", "d"), ((0, route_y), (20, route_y)), (0, 0)),
        ]

    def test_reports_other_route_inside_label_clearance(self) -> None:
        findings = check_label_route_clearance(self._routes(13.99))

        assert [d.code for d in findings] == ["composition/label-route-clearance"]
        assert findings[0].subject["label_edge"] == {"from": "a", "to": "b"}
        assert findings[0].subject["route_edge"] == {"from": "c", "to": "d"}

    def test_clearance_boundary_is_exempt(self) -> None:
        assert check_label_route_clearance(self._routes(14)) == []

    def test_reports_label_struck_through_by_its_own_route(self) -> None:
        findings = check_label_route_clearance(
            [RoutedEdge(Edge("a", "b", label="X"), ((0, 0), (20, 0)), (4, 5))]
        )

        assert [d.code for d in findings] == ["composition/label-route-clearance"]
        assert findings[0].subject["label_edge"] == findings[0].subject["route_edge"]

    def test_quality_profiles_change_label_clearance_severity(self) -> None:
        findings = check_label_route_clearance(self._routes(13.99))

        standard = apply_quality_profile(findings, "standard")
        showcase = apply_quality_profile(findings, "showcase")

        assert [d.severity for d in standard] == ["warning"]
        assert [d.severity for d in showcase] == ["error"]


class TestEdgeLabelVisibility:
    @pytest.mark.parametrize("direction", ["LR", "TB"])
    def test_labels_clear_nodes_and_every_route(self, direction: str) -> None:
        spec = load_spec(
            f"direction: {direction}\n"
            "nodes:\n  - id: a\n  - id: b\n  - id: c\n  - id: d\n"
            "edges:\n"
            "  - {from: a, to: b, label: HTTPS}\n"
            "  - {from: b, to: c, label: invoke}\n"
            "  - {from: a, to: d, label: origin}\n"
        )

        result = do_render(spec, _icon_lookup, "showcase")

        assert [d.code for d in result.diagnostics] == []

    def test_label_stays_off_the_zone_border_it_crosses(self) -> None:
        spec = load_spec(
            "zones:\n  - id: vpc\n"
            "nodes:\n  - id: cdn\n  - {id: api, zone: vpc}\n"
            "edges:\n  - {from: cdn, to: api, label: HTTPS}\n"
        )

        result = do_render(spec, _icon_lookup)

        label, zone = edge_label_box(result.routed_edges[0]), result.zone_boxes["vpc"]
        assert label.x2 < zone.x or (zone.x < label.x and label.x2 < zone.x2)

    def test_labels_without_room_are_reported_not_stacked_silently(self) -> None:
        spec = load_spec(
            "nodes:\n  - id: a\n  - id: b\n"
            "edges:\n"
            "  - {from: a, to: b, label: HTTPS}\n"
            "  - {from: b, to: a, label: publish}\n"
        )
        routes = [
            RoutedEdge(spec.edges[0], ((0, 0), (90, 0)), (10, 30)),
            RoutedEdge(spec.edges[1], ((0, 60), (90, 60)), (10, 30)),
        ]

        findings = check_label_collisions(spec, {}, routes)

        assert [d.code for d in findings] == ["composition/label-collision"]
        assert findings[0].subject == {
            "label_edge": {"from": "b", "to": "a"},
            "other_label_edge": {"from": "a", "to": "b"},
        }

    def test_reports_label_cut_by_a_zone_border(self) -> None:
        spec = load_spec(
            "zones:\n  - id: vpc\n"
            "nodes:\n  - id: a\n  - {id: b, zone: vpc}\n"
            "edges:\n  - {from: a, to: b, label: publish order events}\n"
        )
        zone_boxes = {"vpc": Box(60, 0, 200, 200)}
        routed = RoutedEdge(spec.edges[0], ((0, 100), (150, 100)), (20, 90))

        findings = check_label_collisions(spec, zone_boxes, [routed])

        assert [d.code for d in findings] == ["composition/label-collision"]
        assert findings[0].subject["zone"] == "vpc"

    @pytest.mark.parametrize("direction", ["LR", "TB"])
    def test_source_badge_on_an_unlabelled_edge_stays_clear_of_nodes(
        self, direction: str
    ) -> None:
        spec = load_spec(
            f"direction: {direction}\n"
            "sources:\n"
            f"  - {{id: s, revision: '{'a' * 40}', path: x.py, lines: [1, 2]}}\n"
            "nodes:\n  - {id: a, label: Orders API}\n  - id: b\n  - id: c\n"
            "edges:\n  - {from: a, to: b, sources: [s]}\n  - {from: a, to: c}\n"
        )

        result = do_render(spec, _icon_lookup, source_badges=True)

        badge = edge_text_box(result.routed_edges[0])
        assert badge is not None
        for node in spec.nodes:
            for ink in node_ink_boxes(node, result.node_boxes[node.id]):
                assert not badge.overlaps(ink)

    @pytest.mark.parametrize("label", ["go", ""])
    def test_source_badges_on_parallel_edges_stay_clear_of_lines(
        self, label: str
    ) -> None:
        spec = load_spec(
            "direction: TB\n"
            "sources:\n"
            f"  - {{id: s, revision: '{'a' * 40}', path: x.py, lines: [1, 2]}}\n"
            "nodes: [{id: a}, {id: b}]\n"
            "edges:\n" + f"  - {{from: a, to: b, label: '{label}', sources: [s]}}\n" * 3
        )

        routes = do_render(spec, _icon_lookup, source_badges=True).routed_edges

        for badged in routes:
            text = edge_text_box(badged)
            assert text is not None
            for routed in routes:
                for start, end in zip(routed.points, routed.points[1:]):
                    assert text.gap_to(segment_box(start, end)) > 0

    @pytest.mark.parametrize("direction", ["LR", "TB"])
    def test_sources_take_no_space_until_badges_are_drawn(self, direction: str) -> None:
        spec_text = (
            f"direction: {direction}\n"
            "sources:\n"
            f"  - {{id: s, revision: '{'a' * 40}', path: x.py, lines: [1, 2]}}\n"
            "zones: [{id: z}]\n"
            "nodes: [{id: a, sources: [s]}, {id: b, zone: z}]\n"
            "edges: [{from: b, to: a, label: publish order events, sources: [s]}]\n"
        )

        sourced = do_render(load_spec(spec_text), _icon_lookup)
        plain = do_render(
            load_spec(spec_text.replace(", sources: [s]", "")), _icon_lookup
        )

        assert sourced.svg == plain.svg
        assert sourced.diagnostics == plain.diagnostics

    def test_label_stays_clear_of_a_node_source_badge(self) -> None:
        spec = load_spec(
            "direction: TB\n"
            "sources:\n"
            f"  - {{id: s, revision: '{'a' * 40}', path: x.py, lines: [1, 2]}}\n"
            "nodes: [{id: a, sources: [s]}, {id: b}]\n"
            "edges: [{from: a, to: b, label: HTTPS}]\n"
        )

        result = do_render(spec, _icon_lookup, source_badges=True)

        label = edge_label_box(result.routed_edges[0])
        ink = node_ink_boxes(spec.nodes[0], result.node_boxes["a"])
        assert len(ink) == 3
        assert not any(label.overlaps(box) for box in ink)

    def test_reports_label_hidden_behind_its_target_icon(self) -> None:
        spec = load_spec(
            "nodes:\n  - id: a\n  - id: b\n"
            "edges:\n  - {from: a, to: b, label: hidden}\n"
        )
        boxes = {"a": Box(0, 0, 120, 118), "b": Box(210, 0, 120, 118)}
        icon = icon_box(boxes["b"])
        routed = RoutedEdge(
            spec.edges[0], ((92, 32), (icon.x, 32)), (icon.x + 4, icon.y + 20)
        )

        findings = check_label_node_overlap(spec, boxes, [routed])

        assert [(d.code, d.severity) for d in findings] == [
            ("layout/label-node-overlap", "error")
        ]
        assert findings[0].subject == {"from": "a", "to": "b", "node": "b"}

    def test_canvas_contains_a_label_wider_than_the_nodes(self) -> None:
        label = "a relationship label far wider than its two stacked nodes"
        spec = load_spec(
            "direction: TB\nnodes:\n  - id: a\n  - id: b\n"
            f"edges:\n  - {{from: a, to: b, label: {label}}}\n"
        )

        result = do_render(spec, _icon_lookup)

        width, _ = _svg_size(result.svg)
        assert float(width or 0) >= edge_label_box(result.routed_edges[0]).x2


class TestEditabilityCheck:
    def test_clean_svg_has_no_violations(self) -> None:
        svg = '<svg><g><rect fill="#fff"/><text>hi</text></g></svg>'
        assert check_editability(svg) == []

    def test_detects_raster_image(self) -> None:
        svg = '<svg><image href="data:image/png;base64,abc"/></svg>'
        codes = [d.code for d in check_editability(svg)]
        assert codes == ["editability/forbidden-markup"] * 2

    def test_detects_use_clone(self) -> None:
        svg = '<svg><defs><symbol id="x"/></defs><use href="#x"/></svg>'
        found = check_editability(svg)
        assert [d.code for d in found] == ["editability/forbidden-markup"]
        assert found[0].evidence["marker"] == "<use "

    def test_detects_external_href(self) -> None:
        svg = '<svg><a href="http://example.com/icon.svg"/></svg>'
        found = check_editability(svg)
        assert [d.code for d in found] == ["editability/external-reference"]
        assert all(d.severity == "error" for d in found)


class TestEndToEndRender:
    def test_linear_spec_renders_clean_svg(self) -> None:
        spec = load_spec(LINEAR_SPEC)
        result = do_render(spec, _icon_lookup)
        assert result.svg.startswith("<svg")
        assert result.svg.endswith("</svg>")
        assert check_editability(result.svg) == []

    def test_every_node_has_real_text_label(self) -> None:
        spec = load_spec(LINEAR_SPEC)
        result = do_render(spec, _icon_lookup)
        for label in ("A", "B", "C"):
            assert f">{label}<" in result.svg

    def test_missing_icon_falls_back_without_crashing_and_reports(self) -> None:
        spec_text = "nodes:\n  - id: a\n    label: A\n    service: missing\n"
        spec = load_spec(spec_text)
        result = do_render(spec, _icon_lookup)
        found = [d for d in result.diagnostics if d.code == "icon/not-found"]
        assert [d.subject["node"] for d in found] == ["a"]
        assert found[0].severity == "error"
        assert not result.ok
        assert result.svg.startswith("<svg")

    def test_node_without_service_renders_placeholder_without_diagnostic(self) -> None:
        spec = load_spec("nodes:\n  - id: a\n    label: A\n")
        result = do_render(spec, _icon_lookup)
        assert result.diagnostics == []
        assert result.ok

    def test_zoned_spec_renders_zone_rect(self) -> None:
        spec = load_spec(ZONED_SPEC)
        result = do_render(spec, _icon_lookup)
        assert 'id="zone-vpc"' in result.svg
        assert "VPC" in result.svg

    def test_title_clears_outermost_zone_label(self) -> None:
        spec = load_spec(
            """
title: Cross-Cloud Analytics Mesh
zones:
  - id: region
    label: AWS · us-east-1
  - id: boundary
    label: Ingestion Boundary
    parent: region
nodes:
  - id: source
  - id: destination
    zone: boundary
edges:
  - from: source
    to: destination
"""
        )
        result = do_render(spec, _icon_lookup)
        document = ElementTree.fromstring(result.svg)
        namespace = {"svg": "http://www.w3.org/2000/svg"}
        labels = {
            text.text: text for text in document.findall(".//svg:text", namespace)
        }

        assert (
            float(labels["AWS · us-east-1"].attrib["y"])
            - float(labels["Cross-Cloud Analytics Mesh"].attrib["y"])
            >= 17
        )

    def test_legend_appears_only_with_multiple_edge_types(self) -> None:
        spec_text = "nodes:\n  - id: a\n  - id: b\n  - id: c\nedges:\n  - from: a\n    to: b\n    type: realtime\n  - from: b\n    to: c\n    type: batch\n"
        spec = load_spec(spec_text)
        result = do_render(spec, _icon_lookup)
        assert 'id="legend"' in result.svg

    def test_legend_line_style_matches_the_edges(self) -> None:
        spec = load_spec(
            "nodes:\n  - id: a\n  - id: b\n  - id: c\n"
            "edges:\n"
            "  - {from: a, to: b, type: batch}\n"
            "  - {from: b, to: c, type: event}\n"
        )
        root = ElementTree.fromstring(do_render(spec, _icon_lookup).svg)
        groups = {
            group.get("id"): group
            for group in root.iter("{http://www.w3.org/2000/svg}g")
        }

        batch, event = groups["legend"].findall("{http://www.w3.org/2000/svg}line")
        drawn = groups["edge-a-b"].find("{http://www.w3.org/2000/svg}path")

        assert drawn is not None
        assert drawn.get("stroke-dasharray") is not None
        assert batch.get("stroke-dasharray") == drawn.get("stroke-dasharray")
        assert event.get("stroke-dasharray") is None

    def test_no_legend_with_single_edge_type(self) -> None:
        spec = load_spec(LINEAR_SPEC)
        result = do_render(spec, _icon_lookup)
        assert 'id="legend"' not in result.svg

    def test_icon_body_is_inlined_not_referenced(self) -> None:
        spec = load_spec(LINEAR_SPEC)
        result = do_render(spec, _icon_lookup)
        assert (
            result.svg.count('d="M0,0 L100,100"') == 3
        )  # once per node, inlined each time

    def test_edge_labels_render_as_real_text(self) -> None:
        spec_text = "nodes:\n  - id: a\n  - id: b\nedges:\n  - from: a\n    to: b\n    label: HTTPS\n"
        spec = load_spec(spec_text)
        result = do_render(spec, _icon_lookup)
        assert ">HTTPS<" in result.svg

    def test_dashed_batch_edges_get_dasharray(self) -> None:
        spec_text = "nodes:\n  - id: a\n  - id: b\nedges:\n  - from: a\n    to: b\n    type: batch\n"
        spec = load_spec(spec_text)
        result = do_render(spec, _icon_lookup)
        assert "stroke-dasharray" in result.svg

    def test_unfittable_label_blocks_rendering(self) -> None:
        spec_text = (
            'nodes:\n  - id: a\n    label: "This Is A Genuinely Very Long Label Text"\n'
        )
        spec = load_spec(spec_text)
        result = do_render(spec, _icon_lookup, quality="showcase")

        found = [d for d in result.diagnostics if d.code == "layout/label-overflow"]

        assert [d.subject for d in found] == [{"node": "a", "field": "label"}]
        assert found[0].severity == "error"
        assert not result.ok

    def test_long_label_shrinks_inside_its_node_box(self) -> None:
        label = "XXXXXXXXXXXXXXXXXXXX"
        spec = load_spec(f'nodes:\n  - id: a\n    label: "{label}"\n')
        result = do_render(spec, _icon_lookup)
        font_match = re.search(
            rf'<text x="[^"]+" y="[^"]+" font-size="([\d.]+)" font-weight="600" '
            rf'text-anchor="middle" fill="#1F2937">{label}</text>',
            result.svg,
        )

        assert font_match
        fitted_size = float(font_match.group(1))
        assert 6 <= fitted_size < 12
        assert text_width(label, fitted_size) <= NODE_W - 8 + 1e-6
        assert result.ok

    def test_svg_has_valid_viewbox_matching_dimensions(self) -> None:
        spec = load_spec(LINEAR_SPEC)
        result = do_render(spec, _icon_lookup)
        width_m = re.search(r'width="([\d.]+)"', result.svg)
        vb_m = re.search(r'viewBox="0 0 ([\d.]+) ', result.svg)
        assert width_m and vb_m
        assert float(width_m.group(1)) == pytest.approx(float(vb_m.group(1)))

    def test_node_icon_and_label_share_the_same_horizontal_center(self) -> None:
        """Regression test for a real bug found while showcasing the
        tool: the icon rect was drawn flush at the node box's left edge
        while the label text centered on the full (wider) box, so every
        label rendered ~28px right of its own icon. Extract the icon
        rect's true center and the label's x from real SVG output — not
        just internal layout structs — to catch this even if a future
        change reintroduces the mismatch through a different code path."""
        spec = load_spec("nodes:\n  - id: a\n    label: A\n")
        result = do_render(spec, _icon_lookup)
        rect_m = re.search(
            r'<rect x="([\d.]+)" y="([\d.]+)" width="64" height="64" rx="10"',
            result.svg,
        )
        label_m = re.search(
            r'<text x="([\d.]+)"[^>]*font-weight="600"[^>]*>A<', result.svg
        )
        assert rect_m and label_m
        icon_center_x = float(rect_m.group(1)) + 32
        label_x = float(label_m.group(1))
        assert label_x == pytest.approx(icon_center_x)


class TestZoneOverlapAssertion:
    def test_overlapping_sibling_zones_are_reported_once(self) -> None:
        spec = load_spec(
            "zones:\n  - id: z1\n  - id: z2\n"
            "nodes:\n  - {id: a, zone: z1}\n  - {id: b, zone: z2}\n"
        )
        node_boxes = {"a": Box(20, 20, 120, 94), "b": Box(160, 20, 120, 94)}
        zone_boxes = {"z1": Box(0, 0, 200, 140), "z2": Box(140, 0, 200, 140)}

        found = check_layout(spec, node_boxes, zone_boxes)

        assert [(d.code, d.severity) for d in found] == [
            ("layout/zone-overlap", "error")
        ]
        assert sorted(found[0].subject["zones"]) == ["z1", "z2"]


class TestForeignNodeInZone:
    @pytest.mark.parametrize("edges", ["edges: [{from: user, to: app}]", ""])
    @pytest.mark.parametrize("direction", ["LR", "TB"])
    def test_outside_node_next_to_a_nested_zone_is_not_foreign(
        self, direction: str, edges: str
    ) -> None:
        spec = load_spec(
            f"direction: {direction}\n"
            "zones:\n  - id: region\n  - {id: vnet, parent: region}\n"
            "nodes:\n  - id: user\n  - {id: app, zone: vnet}\n" + edges
        )

        result = do_render(spec, _icon_lookup)

        assert result.diagnostics == []

    def test_external_node_drawn_inside_a_zone_blocks(self) -> None:
        spec = load_spec(
            "zones:\n  - id: core\n"
            "nodes:\n"
            "  - {id: api, zone: core}\n"
            "  - {id: worker, zone: core}\n"
            "  - {id: store, zone: core}\n"
            "  - {id: carrier}\n"
        )
        boxes = {
            "api": Box(100, 100, 120, 118),
            "worker": Box(310, 100, 120, 118),
            "store": Box(520, 262, 120, 118),
            "carrier": Box(520, 100, 120, 118),
        }

        found = check_layout(spec, boxes, {"core": Box(78, 52, 584, 450)})

        assert [(d.code, d.severity) for d in found] == [
            ("layout/foreign-node-in-zone", "error")
        ]
        assert found[0].subject == {"node": "carrier", "zone": "core"}

    def test_members_of_nested_zones_are_not_foreign_to_the_parent(self) -> None:
        spec = load_spec(
            "zones:\n  - id: outer\n  - {id: inner, parent: outer}\n"
            "nodes:\n  - {id: a, zone: inner}\n"
        )
        boxes = {"a": Box(100, 100, 120, 118)}

        zones = {"outer": Box(30, 10, 260, 260), "inner": Box(70, 60, 180, 180)}

        assert check_layout(spec, boxes, zones) == []


class TestRealIconCacheIntegration:
    def test_cache_icon_lookup_reads_real_fixture_style_entry(
        self, tmp_path: object
    ) -> None:
        cache_dir = Path(str(tmp_path))
        sha = "deadbeef"
        entry = fetch_icons.IconEntry(
            slug="lambda",
            name="lambda",
            view_box="0 0 54 56",
            body="<path/>",
            source="fixture",
        )
        stats = fetch_icons.write_cache(cache_dir, sha, "aws", [entry])
        fetch_icons.update_manifest(cache_dir, sha, "aws", stats)
        lookup = CacheIconLookup(cache_dir=cache_dir, sha=sha)
        icon = lookup("aws", "lambda")
        assert icon is not None
        assert icon.view_box == "0 0 54 56"

    def test_cache_miss_returns_none(self, tmp_path: object) -> None:
        lookup = CacheIconLookup(cache_dir=Path(str(tmp_path)), sha="deadbeef")
        assert lookup("aws", "does-not-exist") is None


class TestBundledGenericIconLookup:
    def test_resolves_a_real_catalog_entry(self) -> None:
        lookup = BundledGenericIconLookup()
        icon = lookup("generic", "database")
        assert icon is not None
        assert icon.view_box == "0 0 64 64"
        assert "<" in icon.body

    def test_shapes_without_a_fill_do_not_inherit_black(self) -> None:
        icon = BundledGenericIconLookup()("generic", "database")

        assert icon is not None
        assert ElementTree.fromstring(icon.body).get("fill") == "none"

    def test_ignores_non_generic_provider(self) -> None:
        lookup = BundledGenericIconLookup()
        assert lookup("aws", "database") is None

    def test_unknown_slug_returns_none(self) -> None:
        lookup = BundledGenericIconLookup()
        assert lookup("generic", "not-a-real-icon") is None

    def test_every_documented_slug_in_icons_generic_md_resolves(self) -> None:
        """references/icons-generic.md documents a `service: <slug>` line per
        icon for the agent to copy. If that slug doesn't actually resolve,
        the documentation is lying — this is the same class of drift
        test_service_maps.py guards against for the cloud provider tables."""

        doc = (
            Path(__file__).parent.parent.parent / "references" / "icons-generic.md"
        ).read_text()
        slugs = re.findall(r"`service: ([a-z0-9-]+)`", doc)
        assert len(slugs) >= 20
        lookup = BundledGenericIconLookup()
        missing = [s for s in slugs if lookup("generic", s) is None]
        assert not missing, (
            f"icons-generic.md documents slugs with no catalog entry: {missing}"
        )


class TestCompositeIconLookup:
    def test_falls_through_to_second_lookup_on_miss(self) -> None:
        first = CacheIconLookup(cache_dir=Path("/nonexistent"), sha="x")
        second = BundledGenericIconLookup()
        composite = CompositeIconLookup([first, second])
        icon = composite("generic", "database")
        assert icon is not None

    def test_first_hit_wins(self) -> None:
        def always_a(provider: str, slug: str) -> IconRef | None:
            return IconRef(view_box="A", body="a")

        def always_b(provider: str, slug: str) -> IconRef | None:
            return IconRef(view_box="B", body="b")

        composite = CompositeIconLookup([always_a, always_b])
        icon = composite("generic", "anything")
        assert icon is not None
        assert icon.view_box == "A"

    def test_none_when_every_lookup_misses(self) -> None:
        def always_none(provider: str, slug: str) -> IconRef | None:
            return None

        composite = CompositeIconLookup([always_none, always_none])
        assert composite("aws", "anything") is None


class TestDiagnosticEnvelope:
    def test_unknown_severity_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="unknown severity"):
            Diagnostic(code="spec/x", severity="fatal", message="m")

    def test_empty_suppresses_is_omitted_from_the_payload(self) -> None:
        payload = Diagnostic(
            code="layout/node-overlap", severity="error", message="m"
        ).to_dict()
        assert "suppresses" not in payload
        assert payload["supported_fixes"] == []

    def test_suppresses_is_carried_when_set(self) -> None:
        payload = Diagnostic(
            code="composition/a",
            severity="warning",
            message="m",
            suppresses=("composition/b",),
        ).to_dict()
        assert payload["suppresses"] == ["composition/b"]

    def test_counts_split_by_severity(self) -> None:
        diags = [
            Diagnostic(code="a/x", severity="error", message="m"),
            Diagnostic(code="b/y", severity="warning", message="m"),
            Diagnostic(code="c/z", severity="warning", message="m"),
        ]
        assert count_by_severity(diags) == {"errors": 1, "warnings": 2}


class TestRouteRhythm:
    def _route(self, points: tuple[tuple[float, float], ...]) -> RoutedEdge:
        return RoutedEdge(edge=Edge("a", "b"), points=points, label_pos=(0, 0))

    def test_micro_segment_boundary_is_strict(self) -> None:
        too_short = self._route(((0, 0), (7.99, 0)))
        at_floor = self._route(((0, 0), (8, 0)))

        assert [d.code for d in check_route_rhythm([too_short])] == [
            "composition/micro-segment"
        ]
        assert check_route_rhythm([at_floor]) == []

    def test_interior_segment_boundary_is_strict(self) -> None:
        too_short = self._route(((0, 0), (20, 0), (20, 15.99), (40, 15.99)))
        at_floor = self._route(((0, 0), (20, 0), (20, 16), (40, 16)))

        assert [d.code for d in check_route_rhythm([too_short])] == [
            "composition/short-interior-segment"
        ]
        assert check_route_rhythm([at_floor]) == []

    def test_quality_profiles_change_route_rhythm_severity(self) -> None:
        route = self._route(((0, 0), (7.99, 0)))
        findings = check_route_rhythm([route])

        standard = apply_quality_profile(findings, "standard")
        showcase = apply_quality_profile(findings, "showcase")

        assert [d.severity for d in standard] == ["warning"]
        assert [d.severity for d in showcase] == ["error"]


class TestQualityProfiles:
    def _composition_warning(self) -> Diagnostic:
        return Diagnostic(
            code="composition/micro-segment", severity="warning", message="m"
        )

    def test_standard_leaves_composition_findings_as_warnings(self) -> None:
        out = apply_quality_profile([self._composition_warning()], "standard")
        assert [d.severity for d in out] == ["warning"]

    def test_showcase_raises_composition_findings_to_errors(self) -> None:
        out = apply_quality_profile([self._composition_warning()], "showcase")
        assert [d.severity for d in out] == ["error"]
        assert out[0].code == "composition/micro-segment"

    def test_showcase_leaves_other_namespaces_alone(self) -> None:
        warning = Diagnostic(
            code="layout/label-overflow", severity="warning", message="m"
        )
        out = apply_quality_profile([warning], "showcase")
        assert [d.severity for d in out] == ["warning"]

    def test_unknown_profile_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="unknown quality profile"):
            apply_quality_profile([], "pretty")


class TestDerivedSuppression:
    def test_a_cause_removes_its_derivative(self) -> None:
        cause = Diagnostic(
            code="composition/cause",
            severity="error",
            message="m",
            suppresses=("composition/derived",),
        )
        derived = Diagnostic(
            code="composition/derived", severity="warning", message="m"
        )
        assert suppress_derived([cause, derived]) == [cause]

    def test_unrelated_findings_survive(self) -> None:
        a = Diagnostic(code="layout/node-overlap", severity="error", message="m")
        b = Diagnostic(code="icon/not-found", severity="error", message="m")
        assert suppress_derived([a, b]) == [a, b]

    def test_suppression_is_one_level_and_does_not_resolve_chains(self) -> None:
        # Documented semantics: a dropped record still suppresses, so a
        # chain removes everything below the top. Emitters must therefore
        # declare `suppresses` only for a code they directly explain.
        top = Diagnostic(
            code="composition/top",
            severity="error",
            message="m",
            suppresses=("composition/middle",),
        )
        middle = Diagnostic(
            code="composition/middle",
            severity="warning",
            message="m",
            suppresses=("composition/leaf",),
        )
        leaf = Diagnostic(code="composition/leaf", severity="warning", message="m")
        assert suppress_derived([top, middle, leaf]) == [top]


class TestSpecErrorCodes:
    @pytest.mark.parametrize(
        ("spec_text", "code"),
        [
            ("title: empty\n", "spec/no-nodes"),
            ("nodes:\n  - label: no id\n", "spec/node-missing-id"),
            ("nodes:\n  - id: a\n  - id: a\n", "spec/duplicate-node-id"),
            ("zones:\n  - label: z\nnodes:\n  - id: a\n", "spec/zone-missing-id"),
            ("nodes:\n  - id: a\n    zone: ghost\n", "spec/unknown-zone"),
            (
                "zones:\n  - id: z\n    parent: ghost\nnodes:\n  - id: a\n    zone: z\n",
                "spec/unknown-zone-parent",
            ),
            (
                "zones:\n  - id: z\n    parent: z\nnodes:\n  - id: a\n    zone: z\n",
                "spec/zone-self-parent",
            ),
            (
                "nodes:\n  - id: a\nedges:\n  - from: a\n    to: ghost\n",
                "spec/unknown-edge-node",
            ),
        ],
    )
    def test_each_rejection_carries_its_own_code(
        self, spec_text: str, code: str
    ) -> None:
        with pytest.raises(SpecError) as exc:
            load_spec(spec_text)
        assert exc.value.diagnostic.code == code
        assert exc.value.diagnostic.severity == "error"
        assert exc.value.diagnostic.supported_fixes

    @pytest.mark.parametrize(
        ("zones", "code"),
        [
            ("  - id: z\n", "spec/empty-zone"),
            ("  - {id: x, parent: y}\n  - {id: y, parent: x}\n", "spec/zone-cycle"),
        ],
    )
    def test_undrawable_zones_are_coded_at_the_command_line(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], zones: str, code: str
    ) -> None:
        spec_path = tmp_path / "spec.yaml"
        spec_path.write_text(f"zones:\n{zones}nodes:\n  - id: a\n")

        exit_code = commands.main(["validate", str(spec_path), "--json"])

        assert exit_code == commands.EXIT_FAILURE
        diagnostics = json.loads(capsys.readouterr().out)["diagnostics"]
        assert [d["code"] for d in diagnostics] == [code]

    def test_message_stays_human_readable(self) -> None:
        with pytest.raises(SpecError, match="spec has no nodes"):
            load_spec("title: empty\n")


class TestCliContract:
    def _run(
        self, capsys: pytest.CaptureFixture[str], *argv: str
    ) -> tuple[int, dict[str, object], str]:
        code = commands.main(list(argv))
        captured = capsys.readouterr()
        payload = (
            json.loads(captured.out)
            if "--json" in argv or "--layout-json" in argv
            else {}
        )
        return code, payload, captured.err

    def test_validate_returns_a_parsable_receipt_without_an_artifact(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        spec = tmp_path / "s.yaml"
        spec.write_text("nodes:\n  - id: a\n    label: A\n")
        code, payload, _ = self._run(
            capsys, "validate", str(spec), "--cache-dir", str(tmp_path), "--json"
        )

        assert code == commands.EXIT_OK
        assert payload["ok"] is True
        assert payload["command"] == "validate"
        assert payload["input"]["path"] == str(spec)
        assert payload["input"]["bytes"] == len(spec.read_bytes())
        assert payload["artifact"]["bytes"] > 0
        assert payload["output"] == {"path": None, "written": False}
        assert payload["validation"] == {
            "checks_passed": 11,
            "checks_total": 11,
            "quality": "standard",
            "composition_status": "passed",
            "errors": 0,
            "warnings": 0,
        }
        assert payload["diagnostics"] == []
        assert payload["schema_version"] == RECEIPT_SCHEMA_VERSION

    def test_deliver_commits_the_validated_candidate(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        spec = tmp_path / "s.yaml"
        spec.write_text("nodes:\n  - id: a\n    label: A\n")
        out = tmp_path / "d.svg"
        code, payload, _ = self._run(
            capsys,
            "deliver",
            str(spec),
            "-o",
            str(out),
            "--cache-dir",
            str(tmp_path),
            "--json",
        )

        assert code == commands.EXIT_OK
        assert payload["ok"] is True
        assert payload["command"] == "deliver"
        assert payload["output"] == {"path": str(out), "written": True}
        assert payload["artifact"]["bytes"] == len(out.read_bytes())
        assert payload["artifact"]["sha256"] == sha256(out.read_bytes())

    def test_json_mode_puts_nothing_but_json_on_stdout(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        spec = tmp_path / "s.yaml"
        spec.write_text("nodes:\n  - id: a\n    label: A\n    service: ghost\n")
        code, payload, _ = self._run(
            capsys,
            "validate",
            str(spec),
            "--cache-dir",
            str(tmp_path),
            "--json",
        )
        # A finding is present, so this also proves diagnostics do not leak to
        # stdout as prose alongside the receipt.
        assert code == commands.EXIT_FAILURE
        assert [d["code"] for d in payload["diagnostics"]] == ["icon/not-found"]

    def test_tampered_icon_cache_fails_closed_with_digest_mismatch(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        spec = tmp_path / "s.yaml"
        spec.write_text(
            "provider: aws\nnodes:\n  - id: a\n    label: A\n    service: lambda\n"
        )
        sha = "fixture-sha"
        stats = fetch_icons.write_cache(
            tmp_path,
            sha,
            "aws",
            [
                fetch_icons.IconEntry(
                    slug="lambda",
                    name="lambda",
                    view_box="0 0 1 1",
                    body="<path/>",
                    source="fixture",
                )
            ],
        )
        fetch_icons.update_manifest(tmp_path, sha, "aws", stats)
        (tmp_path / sha / "aws" / "lambda.json").write_text("{}")

        code, payload, _ = self._run(
            capsys,
            "validate",
            str(spec),
            "--cache-dir",
            str(tmp_path),
            "--sha",
            sha,
            "--json",
        )

        assert code == commands.EXIT_FAILURE
        assert [d["code"] for d in payload["diagnostics"]] == ["icon/digest-mismatch"]

    def test_missing_icon_is_an_operational_failure(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        spec = tmp_path / "s.yaml"
        spec.write_text("nodes:\n  - id: a\n    label: A\n    service: ghost\n")
        out = tmp_path / "d.svg"
        code, payload, err = self._run(
            capsys,
            "deliver",
            str(spec),
            "-o",
            str(out),
            "--cache-dir",
            str(tmp_path),
            "--json",
        )
        assert code == commands.EXIT_FAILURE
        assert payload["delivery_stage"] == "check"
        assert payload["output"]["written"] is False
        assert not out.exists()
        assert err == ""

    def test_failed_showcase_delivery_preserves_the_last_good_artifact(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        good_spec = tmp_path / "good.yaml"
        good_spec.write_text("nodes:\n  - id: a\n    label: A\n")
        bad_spec = tmp_path / "bad.yaml"
        bad_spec.write_text(
            'nodes:\n  - id: a\n    label: "This Is A Genuinely Very Long Label Text"\n'
        )
        out = tmp_path / "diagram.svg"

        good_code, _, _ = self._run(
            capsys,
            "deliver",
            str(good_spec),
            "-o",
            str(out),
            "--cache-dir",
            str(tmp_path),
            "--quality",
            "showcase",
            "--json",
        )
        last_good = out.read_bytes()
        bad_code, payload, _ = self._run(
            capsys,
            "deliver",
            str(bad_spec),
            "-o",
            str(out),
            "--cache-dir",
            str(tmp_path),
            "--quality",
            "showcase",
            "--json",
        )

        assert good_code == commands.EXIT_OK
        assert bad_code == commands.EXIT_FAILURE
        assert payload["delivery_stage"] == "check"
        assert [d["code"] for d in payload["diagnostics"]] == ["layout/label-overflow"]
        assert out.read_bytes() == last_good

    def test_invalid_spec_is_an_operational_failure_and_writes_nothing(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        spec = tmp_path / "s.yaml"
        spec.write_text("title: empty\n")
        out = tmp_path / "d.svg"
        code, payload, _ = self._run(
            capsys,
            "deliver",
            str(spec),
            "-o",
            str(out),
            "--cache-dir",
            str(tmp_path),
            "--json",
        )
        assert code == commands.EXIT_FAILURE
        assert payload["output"]["written"] is False
        assert payload["delivery_stage"] == "render"
        assert [d["code"] for d in payload["diagnostics"]] == ["spec/no-nodes"]
        assert not out.exists()

    def test_unreadable_spec_path_is_a_usage_error(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, payload, _ = self._run(
            capsys,
            "deliver",
            str(tmp_path / "nope.yaml"),
            "-o",
            str(tmp_path / "d.svg"),
            "--json",
        )
        assert code == commands.EXIT_USAGE
        assert payload["delivery_stage"] == "input"
        assert [d["code"] for d in payload["diagnostics"]] == ["usage/spec-unreadable"]

    def test_layout_json_is_stable_and_matches_emitted_geometry(
        self, capsys: pytest.CaptureFixture[str], tmp_path: Path
    ) -> None:
        cache_entries = [
            fetch_icons.IconEntry(
                slug=service,
                name=service,
                view_box="0 0 1 1",
                body="<path/>",
                source="fixture",
            )
            for service in ("cloudfront", "api-gateway", "lambda", "dynamodb", "s3")
        ]
        cache_stats = fetch_icons.write_cache(
            tmp_path, "fixture-sha", "aws", cache_entries
        )
        fetch_icons.update_manifest(tmp_path, "fixture-sha", "aws", cache_stats)
        spec_path = (
            Path(__file__).parent.parent.parent / "assets" / "example-serverless.yaml"
        )
        argv = (
            "validate",
            str(spec_path),
            "--cache-dir",
            str(tmp_path),
            "--sha",
            "fixture-sha",
            "--quality",
            "showcase",
            "--layout-json",
        )

        first_code = commands.main(list(argv))
        first_capture = capsys.readouterr()
        second_code = commands.main(list(argv))
        second_capture = capsys.readouterr()
        first_payload = json.loads(first_capture.out)
        expected_layout = json.loads(
            (
                Path(__file__).parent / "fixtures" / "example-serverless.layout.json"
            ).read_text()
        )
        result = do_render(load_spec(spec_path.read_text()), _icon_lookup, "showcase")

        assert first_code == second_code == commands.EXIT_OK
        assert first_capture.out == second_capture.out
        assert first_capture.err == second_capture.err == ""
        assert first_payload["layout"] == expected_layout
        assert not list(tmp_path.glob("*.svg"))
        for reported, routed in zip(
            first_payload["layout"]["edges"], result.routed_edges, strict=True
        ):
            assert reported["points"] == [{"x": x, "y": y} for x, y in routed.points]
            assert f'd="{routed.path_d}"' in result.svg
        assert first_payload["layout"]["labels"] == [
            {
                "edge": {"from": routed.edge.src, "to": routed.edge.dst},
                "text": routed.edge.label,
                "box": box_evidence(edge_label_box(routed)),
            }
            for routed in result.routed_edges
            if routed.edge.label
        ]

    def test_script_entrypoint_runs_validate(self, tmp_path: Path) -> None:
        spec = tmp_path / "s.yaml"
        spec.write_text("nodes:\n  - id: a\n    label: A\n")
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "engine",
                "validate",
                str(spec),
                "--cache-dir",
                str(tmp_path),
                "--json",
            ],
            check=False,
            capture_output=True,
            cwd=Path(commands.__file__).resolve().parents[1],
            text=True,
        )

        assert completed.returncode == commands.EXIT_OK
        assert json.loads(completed.stdout)["command"] == "validate"
        assert completed.stderr == ""

    def test_legacy_cli_is_rejected(self, tmp_path: Path) -> None:
        with pytest.raises(SystemExit) as exc:
            commands.main([str(tmp_path / "s.yaml"), "-o", str(tmp_path / "d.svg")])
        assert exc.value.code == commands.EXIT_USAGE

    def test_unknown_quality_profile_is_a_usage_error(self, tmp_path: Path) -> None:
        with pytest.raises(SystemExit) as exc:
            commands.main(["validate", str(tmp_path / "s.yaml"), "--quality", "pretty"])
        assert exc.value.code == commands.EXIT_USAGE
