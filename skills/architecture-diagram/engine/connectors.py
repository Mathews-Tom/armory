"""What is drawn where a line meets a node: arrows, diamonds and crow's feet."""

from __future__ import annotations

from dataclasses import dataclass

from .model import Edge

ARROW_HEAD_LENGTH = 6.0
ENDING_HALF_WIDTH = 7.0


@dataclass(frozen=True)
class EndGlyph:
    """One line ending, drawn from the end of the line up to the node.

    `path` runs along the x axis from 0 to `length`, where the node begins.
    draw.io applies `drawio_size` to each half of a crow's foot, not to the whole.
    """

    length: float
    path: str
    fill: str
    drawio: str
    drawio_size: int
    drawio_filled: bool = False


GLYPHS = {
    # The outline's mitred corner reaches past the path, so the tip stops short.
    "filled-arrow": EndGlyph(
        10, "M0.5,-4.2 L8.3,0 L0.5,4.2 z", "line", "block", 10, drawio_filled=True
    ),
    "open-arrow": EndGlyph(10, "M0,0 H10 M3,-5 L10,0 L3,5", "none", "open", 10),
    "triangle": EndGlyph(14, "M0,-7 L14,0 L0,7 z", "canvas", "block", 14),
    "diamond": EndGlyph(20, "M0,0 L10,-5 L20,0 L10,5 z", "canvas", "diamondThin", 20),
    "filled-diamond": EndGlyph(
        20, "M0,0 L10,-5 L20,0 L10,5 z", "line", "diamondThin", 20, drawio_filled=True
    ),
    # The bar or circle is the minimum, the mark at the node the maximum.
    "one": EndGlyph(18, "M0,0 H18 M7,-6 V6 M12,-6 V6", "none", "ERmandOne", 10),
    "zero-or-one": EndGlyph(
        18,
        "M8,0 H18 M13,-6 V6 M0,0 a4,4 0 1 0 8,0 a4,4 0 1 0 -8,0",
        "none",
        "ERzeroToOne",
        10,
    ),
    "one-or-more": EndGlyph(
        18, "M0,0 H18 M5,-6 V6 M8,0 L18,-7 M8,0 L18,7", "none", "ERoneToMany", 10
    ),
    "zero-or-more": EndGlyph(
        18,
        "M8,0 H18 M8,0 L18,-7 M8,0 L18,7 M0,0 a4,4 0 1 0 8,0 a4,4 0 1 0 -8,0",
        "none",
        "ERzeroToMany",
        10,
    ),
}
COUNT_GLYPHS = {
    "1": "one",
    "0..1": "zero-or-one",
    "1..*": "one-or-more",
    "0..*": "zero-or-more",
}
_LINE_GLYPHS = {
    "association": (None, "open-arrow"),
    "dependency": (None, "open-arrow"),
    "inheritance": (None, "triangle"),
    "realization": (None, "triangle"),
    "aggregation": ("diamond", None),
    "composition": ("filled-diamond", None),
    "call": (None, "filled-arrow"),
    "reply": (None, "open-arrow"),
    "async": (None, "open-arrow"),
}
DASHED_LINES = ("batch", "dependency", "realization", "reply")


def edge_glyphs(edge: Edge) -> tuple[str | None, str | None] | None:
    """Name the endings at `from` and `to`, or None for a plain arrow."""
    if edge.type == "relationship":
        return COUNT_GLYPHS.get(edge.src_count), COUNT_GLYPHS.get(edge.dst_count)
    return _LINE_GLYPHS.get(edge.type)


def end_lengths(edge: Edge) -> tuple[float, float]:
    """Return the room each ending needs between the line and its node."""
    glyphs = edge_glyphs(edge)
    if glyphs is None:
        return 0.0, ARROW_HEAD_LENGTH
    source, target = (GLYPHS[name].length if name else 0.0 for name in glyphs)
    return source, target


def drawn_counts(edge: Edge) -> tuple[str, str]:
    """Return the counts written as text; a relationship draws its own as marks."""
    if edge.type == "relationship":
        return "", ""
    return edge.src_count, edge.dst_count
