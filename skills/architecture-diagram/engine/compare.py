"""Canonical authored-spec comparison."""

from __future__ import annotations

from bisect import bisect_left
from collections import Counter
from collections.abc import Iterator
from dataclasses import asdict

from .model import SEQUENCE, Block, Spec, Step
from .spec import SpecError, _spec_error
from .theme import LIGHT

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
    "highlight",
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
            # The theme supplies a colour left out, so a new theme edits no node.
            "color": LIGHT.node if node.color == spec.theme.node else node.color,
            "provider": node.provider,
            "owner": node.owner,
            "external": node.external,
            "storage": node.storage,
            "highlight": node.highlight,
            "zone": node.zone,
        }
    return nodes


def _block_paths(steps: tuple[Step, ...], outer: str = "") -> Iterator[str]:
    """Name the blocks around each message of a sequence, outermost first."""
    seen: Counter[str] = Counter()
    for step in steps:
        if not isinstance(step, Block):
            yield outer
            continue
        for number, section in enumerate(step.sections, start=1):
            name = f"{step.kind} [{section.label or f'section {number}'}]"
            seen[name] += 1
            if seen[name] > 1:
                name += f" #{seen[name]}"
            path = f"{outer} > {name}" if outer else name
            yield from _block_paths(section.steps, path)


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


def _longest_rising(values: list[int]) -> set[int]:
    """Return the values of a longest increasing subsequence."""
    tails: list[int] = []
    before: dict[int, int | None] = {}
    for value in values:
        place = bisect_left(tails, value)
        before[value] = tails[place - 1] if place else None
        tails[place : place + 1] = [value]
    kept: set[int] = set()
    last = tails[-1] if tails else None
    while last is not None:
        kept.add(last)
        last = before[last]
    return kept


def _report_reordered(
    changes: list[dict[str, object]], base_ids: list[str], head_ids: list[str]
) -> None:
    """Mark the fewest messages whose move explains the new order."""
    base_place = {edge_id: place for place, edge_id in enumerate(base_ids)}
    shared = [edge_id for edge_id in head_ids if edge_id in base_place]
    in_place = _longest_rising([base_place[edge_id] for edge_id in shared])
    previous = [
        dict(zip(ids, [None, *ids], strict=False)) for ids in (base_ids, head_ids)
    ]
    for change in changes:
        edge_id, status = change["id"], change["status"]
        fields = change["changed_fields"]
        assert isinstance(edge_id, str)
        assert isinstance(status, list) and isinstance(fields, list)
        if edge_id not in shared or base_place[edge_id] in in_place:
            continue
        change["status"] = [s for s in status if s != "unchanged"] + ["reordered"]
        base, head = (order[edge_id] for order in previous)
        if base != head:
            fields.append({"path": "/after", "base": base, "head": head})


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
