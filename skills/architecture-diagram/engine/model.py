"""Authored diagram model objects."""

from __future__ import annotations

from dataclasses import dataclass, field

from .theme import LIGHT, Theme

ARCHITECTURE = "architecture"
SEQUENCE = "sequence"
ICON_SHAPE = "icon"

# The shapes each diagram type accepts; the first is its default.
DIAGRAM_SHAPES = {
    ARCHITECTURE: (ICON_SHAPE,),
    "flowchart": ("process", "decision", "terminal", "data", "subprocess"),
    "state": ("state", "start", "end", "choice"),
    "erd": ("entity",),
    "class": ("class", "interface", "abstract", "enum"),
    SEQUENCE: ("participant", "actor"),
}
FLOW_TYPES = ("flowchart", "state")
RELATION_TYPES = ("erd", "class")

# The line types these diagrams accept; the first is the default.
DIAGRAM_LINES = {
    "erd": ("relationship",),
    "class": (
        "association",
        "inheritance",
        "realization",
        "aggregation",
        "composition",
        "dependency",
    ),
    SEQUENCE: ("call", "reply", "async"),
}
# Lines that point from a child to its parent, which is placed first.
PARENT_LINES = ("inheritance", "realization")
# Fixed symbols that have no room for text.
MARKER_SHAPES = ("start", "end", "choice")
# Blocks with one section, and blocks with two or more.
SINGLE_BLOCKS = ("opt", "loop")
SPLIT_BLOCKS = ("alt", "par")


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
    color: str = LIGHT.node
    provider: str = "generic"
    owner: str | None = None
    external: bool = False
    storage: bool = False
    sources: tuple[str, ...] = ()
    shape: str = ICON_SHAPE
    fields: tuple[Field, ...] = ()
    attributes: tuple[str, ...] = ()
    methods: tuple[str, ...] = ()
    highlight: bool = False
    # Whether the spec sets `color`; otherwise it is the theme's.
    own_color: bool = False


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


@dataclass(frozen=True)
class Section:
    """Messages that run under one condition."""

    label: str
    steps: tuple[Step, ...]


@dataclass(frozen=True)
class Block:
    """A framed part of a sequence: a choice, an option, a loop or parallel work."""

    kind: str
    sections: tuple[Section, ...]


# One entry of a sequence: the index of a message in `Spec.edges`, or a block.
Step = int | Block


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
    steps: tuple[Step, ...] = ()
    theme: Theme = LIGHT
