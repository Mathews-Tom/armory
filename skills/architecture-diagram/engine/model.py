"""Authored diagram model objects."""

from __future__ import annotations

from dataclasses import dataclass, field

ARCHITECTURE = "architecture"
ICON_SHAPE = "icon"

# The shapes each diagram type accepts; the first is its default.
DIAGRAM_SHAPES = {
    ARCHITECTURE: (ICON_SHAPE,),
    "flowchart": ("process", "decision", "terminal", "data", "subprocess"),
    "state": ("state", "start", "end", "choice"),
}
# Fixed symbols that have no room for text.
MARKER_SHAPES = ("start", "end", "choice")


@dataclass(frozen=True)
class SourceReference:
    """One immutable authored source location."""

    id: str
    revision: str
    path: str
    lines: tuple[int, int]


@dataclass
class Node:
    id: str
    label: str
    service: str | None = None
    sublabel: str = ""
    zone: str | None = None
    color: str = "#3A3A3A"
    provider: str = "generic"
    owner: str | None = None
    external: bool = False
    storage: bool = False
    sources: tuple[str, ...] = ()
    shape: str = ICON_SHAPE


@dataclass
class Zone:
    id: str
    label: str
    parent: str | None = None
    kind: str = "generic"


@dataclass
class Edge:
    src: str
    dst: str
    label: str = ""
    type: str = "default"
    id: str | None = None
    sources: tuple[str, ...] = ()


@dataclass
class Spec:
    title: str
    direction: str
    provider: str
    nodes: list[Node]
    zones: list[Zone]
    edges: list[Edge]
    profile: str | None = None
    sources: list[SourceReference] = field(default_factory=list)
    type: str = ARCHITECTURE
