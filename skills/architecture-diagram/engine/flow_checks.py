"""Blocking checks on the logic of flowcharts and state diagrams."""

from __future__ import annotations

from collections import Counter

from .diagnostics import SEVERITY_ERROR, Diagnostic
from .model import ARCHITECTURE, Edge, Node, Spec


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


def _check_branches(node: Node, branches: list[Edge]) -> list[Diagnostic]:
    subject: dict[str, object] = {"node": node.id}
    if len(branches) < 2:
        return [
            _finding(
                "flow/single-branch",
                f"{node.shape} {node.id!r} has {len(branches)} outgoing connections; "
                "a branch needs at least two",
                subject,
                {"branches": [edge.dst for edge in branches]},
                "add the missing branch",
                "use another `shape` if nothing is decided here",
            )
        ]
    findings = [
        _finding(
            "flow/unlabelled-branch",
            f"branch {edge.src!r}->{edge.dst!r} does not say when it is taken",
            {"from": edge.src, "to": edge.dst},
            {"label": edge.label},
            "set the edge's `label` to the answer or condition that selects it",
        )
        for edge in branches
        if not edge.label.strip()
    ]
    answers = Counter(edge.label.strip().casefold() for edge in branches)
    findings += [
        _finding(
            "flow/duplicate-branch",
            f"{node.shape} {node.id!r} has {count} branches labelled {answer!r}",
            subject,
            {"label": answer, "count": count},
            "give each branch a different condition",
            "merge branches taken on the same condition",
        )
        for answer, count in answers.items()
        if answer and count > 1
    ]
    return findings


def _unreachable(spec: Spec) -> list[str]:
    """List nodes no entry leads to; without an entry, nothing can be said."""
    entered = {edge.dst for edge in spec.edges if edge.src != edge.dst}
    pending = [
        node.id
        for node in spec.nodes
        if node.shape == "start"
        or (node.shape == "terminal" and node.id not in entered)
    ]
    if not pending:
        return []
    reached = set(pending)
    while pending:
        current = pending.pop()
        following = {edge.dst for edge in spec.edges if edge.src == current}
        pending += following - reached
        reached |= following
    return [node.id for node in spec.nodes if node.id not in reached]


def check_flow(spec: Spec) -> list[Diagnostic]:
    """Report flow logic that a reader could not follow from the drawing."""
    if spec.type == ARCHITECTURE:
        return []
    findings: list[Diagnostic] = []
    for node in spec.nodes:
        if node.shape in ("decision", "choice"):
            branches = [edge for edge in spec.edges if edge.src == node.id]
            findings += _check_branches(node, branches)
        if node.shape == "start" and any(edge.dst == node.id for edge in spec.edges):
            findings.append(
                _finding(
                    "flow/into-start",
                    f"start {node.id!r} has an incoming connection",
                    {"node": node.id},
                    {"from": [e.src for e in spec.edges if e.dst == node.id]},
                    "point the connection at the first real state",
                )
            )
        if node.shape == "end" and any(edge.src == node.id for edge in spec.edges):
            findings.append(
                _finding(
                    "flow/out-of-end",
                    f"end {node.id!r} has an outgoing connection",
                    {"node": node.id},
                    {"to": [e.dst for e in spec.edges if e.src == node.id]},
                    "make it an ordinary state if the flow continues",
                )
            )
    unreachable = _unreachable(spec)
    if unreachable:
        entry = "start" if spec.type == "state" else "terminal"
        findings.append(
            _finding(
                "flow/unreachable-node",
                f"no connection leads from an entry to {unreachable}",
                {"nodes": unreachable},
                {"entry_shape": entry},
                "add the missing connection",
                f"add a `shape: {entry}` node in front of it if it is another entry",
                "delete the node",
            )
        )
    return findings
