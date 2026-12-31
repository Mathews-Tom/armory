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
    "erd": ("entity",),
    "class": ("class", "interface", "abstract", "enum"),
}
FLOW_TYPES = ("flowchart", "state")
RELATION_TYPES = ("erd", "class")

# The line types a relation diagram accepts; the first is its default.
RELATION_LINES = {
    "erd": ("relationship",),
    "class": (
        "association",
        "inheritance",
        "realization",
        "aggregation",
        "composition",
        "dependency",
    ),
}
# Lines that point from a child to its parent, which is placed first.
PARENT_LINES = ("inheritance", "realization")
# Fixed symbols that have no room for text.
MARKER_SHAPES = ("start", "end", "choice")


@dataclass(frozen=True)
class SourceReference:
    """One immutable authored source location."""

    id: str
    revision: str
    path: str
    lines: tuple[int, int]


@dataclass(frozen=True)
class Field:
    """One column of an entity."""

    name: str
    type: str = ""
    keys: tuple[str, ...] = ()
    references: tuple[str, str] | None = None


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
    fields: tuple[Field, ...] = ()
    attributes: tuple[str, ...] = ()
    methods: tuple[str, ...] = ()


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
    src_count: str = ""
    dst_count: str = ""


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
