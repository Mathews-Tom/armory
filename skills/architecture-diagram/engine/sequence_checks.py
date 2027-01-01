"""Blocking checks on the logic of sequence diagrams."""

from __future__ import annotations

from collections.abc import Iterator

from .diagnostics import SEVERITY_ERROR, Diagnostic
from .model import SEQUENCE, Block, Spec, Step
from .sequence import match_replies


def _blocks(steps: tuple[Step, ...]) -> Iterator[Block]:
    for step in steps:
        if isinstance(step, Block):
            yield step
            for section in step.sections:
                yield from _blocks(section.steps)


def _check_sections(spec: Spec, block: Block) -> list[Diagnostic]:
    findings = []
    seen: set[str] = set()
    for number, section in enumerate(block.sections, start=1):
        subject: dict[str, object] = {"block": block.kind, "section": number}
        if not section.label:
            code = "sequence/unlabelled-section"
            message = f"section {number} of a {block.kind!r} block has no `label`"
            fix = "set `label` to the condition under which these messages run"
        elif section.label in seen:
            code = "sequence/duplicate-section"
            message = f"two sections of a {block.kind!r} block run on {section.label!r}"
            fix = "give each section its own condition, or merge the two"
        else:
            seen.add(section.label)
            continue
        first = next(_messages(section.steps))
        edge = spec.edges[first]
        findings.append(
            Diagnostic(
                code=code,
                severity=SEVERITY_ERROR,
                message=message,
                subject=subject,
                evidence={
                    "first_message": {
                        "from": edge.src,
                        "to": edge.dst,
                        "label": edge.label,
                    }
                },
                supported_fixes=(fix,),
            )
        )
    return findings


def _messages(steps: tuple[Step, ...]) -> Iterator[int]:
    for step in steps:
        if isinstance(step, Block):
            for section in step.sections:
                yield from _messages(section.steps)
        else:
            yield step


def check_sequence(spec: Spec) -> list[Diagnostic]:
    """Report conditions left out and replies that answer no call."""
    if spec.type != SEQUENCE:
        return []
    findings = []
    for block in _blocks(spec.steps):
        if block.kind != "par":
            findings += _check_sections(spec, block)
    _, unanswerable = match_replies(spec)
    for index in unanswerable:
        edge = spec.edges[index]
        findings.append(
            Diagnostic(
                code="sequence/reply-without-call",
                severity=SEVERITY_ERROR,
                message=(
                    f"reply {edge.src!r}->{edge.dst!r} {edge.label!r} answers no open "
                    f"call from {edge.dst!r} to {edge.src!r}"
                ),
                subject={"from": edge.src, "to": edge.dst},
                evidence={"label": edge.label, "message": index + 1},
                supported_fixes=(
                    "add the `call` it answers above it",
                    "set the message it answers to `type: call`",
                    "set its own `type` to `call` or `async`",
                ),
            )
        )
    return findings
