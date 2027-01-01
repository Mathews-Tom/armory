"""Blocking checks on the logic of entity-relationship and class diagrams."""

from __future__ import annotations

from .diagnostics import SEVERITY_ERROR, Diagnostic
from .model import PARENT_LINES, Edge, Node, Spec


def _finding(
    code: str,
    message: str,
    subject: dict[str, object],
    evidence: dict[str, object],
    *fixes: str,
) -> Diagnostic:
    return Diagnostic(
        code=code,
        severity=SEVERITY_ERROR,
        message=message,
        subject=subject,
        evidence=evidence,
        supported_fixes=fixes,
    )


def _edge_subject(edge: Edge) -> dict[str, object]:
    return {"from": edge.src, "to": edge.dst}


def _check_counts(spec: Spec) -> list[Diagnostic]:
    findings = []
    for edge in spec.edges:
        missing = [
            name
            for name, count in (
                ("from_count", edge.src_count),
                ("to_count", edge.dst_count),
            )
            if not count
        ]
        if missing:
            findings.append(
                _finding(
                    "relation/missing-count",
                    f"relationship {edge.src!r}->{edge.dst!r} does not say how many: "
                    f"set {' and '.join(missing)}",
                    _edge_subject(edge),
                    {"missing": missing},
                    "set `from_count` and `to_count` to 1, 0..1, 1..* or 0..*",
                )
            )
    return findings


def _check_references(spec: Spec) -> list[Diagnostic]:
    """Compare each `references` with the entities, fields and lines it implies."""
    findings = []
    fields = {node.id: {field.name for field in node.fields} for node in spec.nodes}
    for node in spec.nodes:
        for field in node.fields:
            if field.references is None:
                continue
            entity, column = field.references
            subject: dict[str, object] = {"node": node.id, "field": field.name}
            evidence: dict[str, object] = {"references": f"{entity}.{column}"}
            if column not in fields.get(entity, ()):
                findings.append(
                    _finding(
                        "relation/unknown-reference",
                        f"{node.id}.{field.name} references {entity}.{column}, "
                        "which does not exist",
                        subject,
                        evidence,
                        "write it as `entity_id.field_name`",
                        "add the field, or drop `references` if it is out of scope",
                    )
                )
                continue
            # The count at the referenced entity, for every line between the two.
            counts = [
                count
                for edge in spec.edges
                for end, other_end, count in (
                    (edge.src, edge.dst, edge.src_count),
                    (edge.dst, edge.src, edge.dst_count),
                )
                if (end, other_end) == (entity, node.id)
            ]
            if not counts:
                findings.append(
                    _finding(
                        "relation/unlinked-reference",
                        f"{node.id}.{field.name} references {entity}.{column}, "
                        f"but no relationship connects {node.id!r} and {entity!r}",
                        subject,
                        evidence,
                        "add the relationship under `edges`",
                    )
                )
            elif all(count in ("1..*", "0..*") for count in counts):
                findings.append(
                    _finding(
                        "relation/count-contradicts-key",
                        f"{node.id}.{field.name} points at one {entity!r}, "
                        f"but the relationship allows many",
                        subject,
                        {**evidence, "counts": counts},
                        f"set the count at {entity!r} to 1 or 0..1",
                        "model many-to-many through an entity that holds both keys",
                    )
                )
    return findings


def _check_parents(spec: Spec) -> list[Diagnostic]:
    findings = []
    shapes = {node.id: node.shape for node in spec.nodes}
    for edge in spec.edges:
        if edge.type not in PARENT_LINES:
            continue
        child, parent = shapes[edge.src], shapes[edge.dst]
        expected = (
            "realization"
            if parent == "interface" and child != "interface"
            else "inheritance"
        )
        if edge.type != expected:
            findings.append(
                _finding(
                    "relation/wrong-parent-line",
                    f"{edge.type} from {child} {edge.src!r} to {parent} {edge.dst!r} "
                    f"should be {expected}",
                    _edge_subject(edge),
                    {"type": edge.type, "from_shape": child, "to_shape": parent},
                    f"set the edge's `type` to `{expected}`",
                    "point the line from the child to its parent",
                )
            )
        if edge.src_count or edge.dst_count:
            findings.append(
                _finding(
                    "relation/count-on-parent",
                    f"{edge.type} {edge.src!r}->{edge.dst!r} cannot have a count",
                    _edge_subject(edge),
                    {"from_count": edge.src_count, "to_count": edge.dst_count},
                    "drop `from_count` and `to_count`",
                    "use `association` if one object holds the other",
                )
            )
    return findings


def _own_ancestors(node: Node, parents: dict[str, set[str]]) -> bool:
    reached: set[str] = set()
    pending = list(parents.get(node.id, ()))
    while pending:
        current = pending.pop()
        if current not in reached:
            reached.add(current)
            pending += parents.get(current, ())
    return node.id in reached


def _check_inheritance_loops(spec: Spec) -> list[Diagnostic]:
    parents: dict[str, set[str]] = {}
    for edge in spec.edges:
        if edge.type in PARENT_LINES:
            parents.setdefault(edge.src, set()).add(edge.dst)
    looped = [node.id for node in spec.nodes if _own_ancestors(node, parents)]
    if not looped:
        return []
    return [
        _finding(
            "relation/inheritance-loop",
            f"{looped} inherit from themselves",
            {"nodes": looped},
            {},
            "remove or turn around one of the lines between them",
        )
    ]


def check_relations(spec: Spec) -> list[Diagnostic]:
    """Report relations that contradict each other or leave out a count."""
    if spec.type == "erd":
        return _check_counts(spec) + _check_references(spec)
    if spec.type == "class":
        return _check_parents(spec) + _check_inheritance_loops(spec)
    return []
