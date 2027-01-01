"""Deterministically compose a validated spec into editable SVG."""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from .diagnostics import (
    QUALITY_STANDARD,
    SEVERITY_ERROR,
    Diagnostic,
    apply_quality_profile,
    suppress_derived,
)
from .geometry_checks import (
    check_ambiguous_corridors,
    check_edge_through_node,
    check_label_collisions,
    check_label_node_overlap,
    check_label_route_clearance,
    check_layout,
    check_proper_crossings,
    check_route_rhythm,
)
from .elk import compute_layout
from .flow_checks import check_flow
from .icons import IconCacheError, IconLookup, IconRef
from .layout import Box
from .model import SEQUENCE, Spec
from .profile import check_deployment_profile
from .relation_checks import check_relations
from .routing import RoutedEdge
from .sequence import SequenceParts, compute_sequence_layout
from .sequence_checks import check_sequence
from .theme_checks import check_theme
from .svg import check_editability, emit_svg


@dataclass
class RenderResult:
    svg: str
    diagnostics: list[Diagnostic] = field(default_factory=list)
    node_boxes: dict[str, Box] = field(default_factory=dict)
    zone_boxes: dict[str, Box] = field(default_factory=dict)
    routed_edges: list[RoutedEdge] = field(default_factory=list)
    icons: dict[str, IconRef | None] = field(default_factory=dict)
    sequence: SequenceParts | None = None

    @property
    def errors(self) -> list[Diagnostic]:
        return [d for d in self.diagnostics if d.severity == SEVERITY_ERROR]

    @property
    def ok(self) -> bool:
        return not self.errors


def without_sources(spec: Spec) -> Spec:
    """Drop source references, so badges that are not drawn take no space."""
    return replace(
        spec,
        nodes=[replace(node, sources=()) for node in spec.nodes],
        edges=[replace(edge, sources=()) for edge in spec.edges],
    )


def render(
    spec: Spec,
    icon_lookup: IconLookup,
    quality: str = QUALITY_STANDARD,
    source_badges: bool = False,
) -> RenderResult:
    if not source_badges:
        spec = without_sources(spec)
    diagnostics: list[Diagnostic] = []
    diagnostics += check_deployment_profile(spec)
    diagnostics += check_flow(spec)
    diagnostics += check_relations(spec)
    diagnostics += check_sequence(spec)
    diagnostics += check_theme(spec)
    sequence = None
    if spec.type == SEQUENCE:
        layout, sequence = compute_sequence_layout(spec)
    else:
        layout = compute_layout(spec)
    node_boxes, zone_boxes = layout.node_boxes, layout.zone_boxes
    routed_edges = layout.routed_edges
    diagnostics += check_layout(spec, node_boxes, zone_boxes)
    diagnostics += check_route_rhythm(routed_edges)
    diagnostics += check_edge_through_node(node_boxes, routed_edges)
    diagnostics += check_proper_crossings(routed_edges)
    diagnostics += check_ambiguous_corridors(routed_edges)
    diagnostics += check_label_node_overlap(spec, node_boxes, routed_edges)
    diagnostics += check_label_collisions(spec, zone_boxes, routed_edges)
    diagnostics += check_label_route_clearance(routed_edges)

    icons: dict[str, IconRef | None] = {}
    for node in spec.nodes:
        if not node.service:
            icons[node.id] = None
            continue
        try:
            icons[node.id] = icon_lookup(node.provider, node.service)
        except IconCacheError as exc:
            diagnostics.append(exc.diagnostic)
            icons[node.id] = None

    svg = emit_svg(
        spec,
        node_boxes,
        zone_boxes,
        routed_edges,
        icons,
        diagnostics,
        source_badges,
        sequence,
    )
    diagnostics += check_editability(svg)
    diagnostics = apply_quality_profile(suppress_derived(diagnostics), quality)
    return RenderResult(
        svg=svg,
        diagnostics=diagnostics,
        node_boxes=node_boxes,
        zone_boxes=zone_boxes,
        routed_edges=routed_edges,
        icons=icons,
        sequence=sequence,
    )
