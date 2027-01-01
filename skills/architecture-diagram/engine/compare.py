"""Canonical authored-spec comparison."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import asdict
from difflib import SequenceMatcher

from .model import SEQUENCE, Block, Spec, Step
from .spec import SpecError, _spec_error

_NODE_SEMANTIC_FIELDS = (
    "label",
    "service",
    "sublabel",
    "shape",
    "fields",
    "attributes",
    "methods",
    "color",
    "provider",
    "owner",
    "external",
    "storage",
)
_NODE_SCOPE_FIELDS = ("zone",)
_EDGE_SEMANTIC_FIELDS = ("label", "type", "from_count", "to_count", "block")
_EDGE_ROUTE_FIELDS = ("from", "to")


def _comparison_error(
    code: str,
    message: str,
    subject: dict[str, object],
    evidence: dict[str, object],
    supported_fixes: tuple[str, ...],
) -> SpecError:
    return _spec_error(code, message, subject, evidence, supported_fixes)


def _canonical_nodes(spec: Spec) -> dict[str, dict[str, object]]:
    nodes: dict[str, dict[str, object]] = {}
    for node in spec.nodes:
        if not isinstance(node.id, str) or not node.id:
            raise _comparison_error(
                "compare/invalid-node-id",
                "comparison requires every node to have a non-blank string id",
                {"node": node.id},
                {"id": node.id},
                ("set each node `id` to a non-blank string",),
            )
        nodes[node.id] = {
            "label": node.label,
            "service": node.service,
            "sublabel": node.sublabel,
            "shape": node.shape,
            "fields": [asdict(field) for field in node.fields],
            "attributes": list(node.attributes),
            "methods": list(node.methods),
            "color": node.color,
            "provider": node.provider,
            "owner": node.owner,
            "external": node.external,
            "storage": node.storage,
            "zone": node.zone,
        }
    return nodes


def _block_paths(steps: tuple[Step, ...], outer: str = "") -> Iterator[str]:
    """Name the blocks around each message of a sequence, outermost first."""
    for step in steps:
        if not isinstance(step, Block):
            yield outer
            continue
        for section in step.sections:
            name = f"{step.kind} [{section.label}]" if section.label else step.kind
            yield from _block_paths(
                section.steps, f"{outer} > {name}" if outer else name
            )


def _canonical_edges(spec: Spec) -> dict[str, dict[str, object]]:
    edges: dict[str, dict[str, object]] = {}
    for edge, block in zip(spec.edges, _block_paths(spec.steps), strict=True):
        if not isinstance(edge.id, str) or not edge.id:
            raise _comparison_error(
                "compare/missing-edge-id",
                "comparison requires every edge to have a non-blank authored id",
                {"edge": {"from": edge.src, "to": edge.dst}},
                {"id": edge.id},
                ("set a unique non-blank `id` on every edge",),
            )
        if edge.id in edges:
            raise _comparison_error(
                "compare/duplicate-edge-id",
                f"comparison found duplicate edge id {edge.id!r}",
                {"edge": edge.id},
                {"id": edge.id},
                ("make every edge `id` unique within its specification",),
            )
        edges[edge.id] = {
            "from": edge.src,
            "to": edge.dst,
            "label": edge.label,
            "type": edge.type,
            "from_count": edge.src_count,
            "to_count": edge.dst_count,
            "block": block,
        }
    return edges


def _field_changes(
    base: dict[str, object], head: dict[str, object], fields: tuple[str, ...]
) -> list[dict[str, object]]:
    return [
        {"path": f"/{field}", "base": base[field], "head": head[field]}
        for field in fields
        if base[field] != head[field]
    ]


def _compare_entities(
    base: dict[str, dict[str, object]],
    head: dict[str, dict[str, object]],
    semantic_fields: tuple[str, ...],
    relocation_fields: tuple[str, ...],
    relocation_status: str,
) -> list[dict[str, object]]:
    changes: list[dict[str, object]] = []
    for entity_id in sorted(base.keys() | head.keys()):
        before = base.get(entity_id)
        after = head.get(entity_id)
        if before is None:
            changes.append(
                {
                    "id": entity_id,
                    "status": ["added"],
                    "changed_fields": [],
                    "before": None,
                    "after": after,
                }
            )
            continue
        if after is None:
            changes.append(
                {
                    "id": entity_id,
                    "status": ["removed"],
                    "changed_fields": [],
                    "before": before,
                    "after": None,
                }
            )
            continue

        semantic_changes = _field_changes(before, after, semantic_fields)
        relocation_changes = _field_changes(before, after, relocation_fields)
        status = []
        if semantic_changes:
            status.append("changed")
        if relocation_changes:
            status.append(relocation_status)
        changes.append(
            {
                "id": entity_id,
                "status": status or ["unchanged"],
                "changed_fields": semantic_changes + relocation_changes,
            }
        )
    return changes


def _report_reordered(
    changes: list[dict[str, object]], base_ids: list[str], head_ids: list[str]
) -> None:
    """Mark messages that run earlier or later among those both specs have."""
    base_order = [edge_id for edge_id in base_ids if edge_id in head_ids]
    head_order = [edge_id for edge_id in head_ids if edge_id in base_ids]
    matcher = SequenceMatcher(None, base_order, head_order, autojunk=False)
    in_place = {
        edge_id
        for match in matcher.get_matching_blocks()
        for edge_id in base_order[match.a : match.a + match.size]
    }

    def before(order: list[str], edge_id: str) -> str | None:
        index = order.index(edge_id)
        return order[index - 1] if index else None

    for change in changes:
        edge_id, status = change["id"], change["status"]
        fields = change["changed_fields"]
        assert isinstance(edge_id, str)
        assert isinstance(status, list) and isinstance(fields, list)
        if edge_id not in base_order or edge_id in in_place:
            continue
        change["status"] = [s for s in status if s != "unchanged"] + ["reordered"]
        fields.append(
            {
                "path": "/after",
                "base": before(base_order, edge_id),
                "head": before(head_order, edge_id),
            }
        )


def compare_specs(base: Spec, head: Spec) -> dict[str, list[dict[str, object]]]:
    """Compare canonical authored IR only; no generated geometry participates."""
    base_edges, head_edges = _canonical_edges(base), _canonical_edges(head)
    edges = _compare_entities(
        base_edges, head_edges, _EDGE_SEMANTIC_FIELDS, _EDGE_ROUTE_FIELDS, "rerouted"
    )
    if base.type == head.type == SEQUENCE:
        _report_reordered(edges, list(base_edges), list(head_edges))
    return {
        "nodes": _compare_entities(
            _canonical_nodes(base),
            _canonical_nodes(head),
            _NODE_SEMANTIC_FIELDS,
            _NODE_SCOPE_FIELDS,
            "moved",
        ),
        "edges": edges,
    }
