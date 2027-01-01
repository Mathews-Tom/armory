"""Node outlines: how large each shape is and where a line meets its edge."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from itertools import pairwise
from math import ceil, sqrt

from .layout import (
    ICON,
    NODE_LABEL_FONT_SIZE,
    NODE_SUBLABEL_FONT_SIZE,
    NODE_W,
    SOURCE_BADGE_FONT_SIZE,
    SOURCE_BADGE_LINE_H,
    Box,
    is_full_width,
    node_height,
    source_badge_text,
    text_width,
)
from .model import DIAGRAM_SHAPES, ICON_SHAPE, MARKER_SHAPES, RELATION_TYPES, Node

LABEL_LINE_H = 16
SUBLABEL_LINE_H = 14
DATA_SLANT = 16
SUBPROCESS_BAR = 8
STATE_RADIUS = 10
MARKER_SIZE = 28
MAX_TERMINAL_RADIUS = 28
ACTOR_FIGURE_W = 24
ACTOR_FIGURE_H = 36
ACTOR_TEXT_GAP = 4
TABLE_SHAPES = tuple(
    shape for diagram_type in RELATION_TYPES for shape in DIAGRAM_SHAPES[diagram_type]
)
TABLE_ROW_H = 20
TABLE_RULE_H = 8
TABLE_ROW_FONT_SIZE = 11.0
TABLE_KEY_FONT_SIZE = 9.0
TABLE_PADDING = 10
PORT_GUTTER = 8.0
PORT_MAX_SPACING = 14.0

_TEXT_LIMIT = 180.0
_DECISION_TEXT_LIMIT = 120.0
_PADDING_X = 16
_PADDING_Y = 12
_MIN_WIDTH = 96
_MIN_HEIGHT = 40
_MIN_TABLE_WIDTH = 120
# Lets lines on a small table move to straighten short steps.
_TABLE_SHIFT_ROOM = 24
_TABLE_HEADER_PADDING = 6
_TABLE_COLUMN_GAP = 12
_STEREOTYPES = {"interface": "«interface»", "enum": "«enumeration»"}
_MIN_DECISION_HEIGHT = 64
_DECISION_STRETCH = 2.4
# Punctuation that must not start a line.
_CLOSING = frozenset("、。，．！？：；）」』】》〉")


@dataclass(frozen=True)
class ShapeText:
    """The wrapped lines drawn inside one shape, and the room they need."""

    label: list[str]
    sublabel: list[str]
    width: float
    height: float


def _breakable_pieces(text: str) -> list[str]:
    """Split text where a line may end: between words and full-width characters.

    A piece that follows a space keeps it, so joining pieces restores the text.
    """
    pieces: list[str] = []
    for word in text.split():
        pieces.append(f" {word[0]}")
        for previous, character in pairwise(word):
            breakable = is_full_width(previous) or is_full_width(character)
            if breakable and character not in _CLOSING:
                pieces.append(character)
            else:
                pieces[-1] += character
    return pieces


def wrap_text(text: str, font_size: float, limit: float) -> list[str]:
    """Break text into lines; a single word wider than the limit stays whole."""
    lines: list[str] = []
    for piece in _breakable_pieces(text):
        if lines and text_width(lines[-1] + piece, font_size) <= limit:
            lines[-1] += piece
        else:
            lines.append(piece.lstrip())
    return lines


def shape_text(node: Node) -> ShapeText:
    """Wrap a node's text to the width its shape reads best at."""
    limit = _DECISION_TEXT_LIMIT if node.shape == "decision" else _TEXT_LIMIT
    label = wrap_text(node.label, NODE_LABEL_FONT_SIZE, limit)
    sublabel = wrap_text(node.sublabel, NODE_SUBLABEL_FONT_SIZE, limit)
    widths = [text_width(line, NODE_LABEL_FONT_SIZE) for line in label]
    widths += [text_width(line, NODE_SUBLABEL_FONT_SIZE) for line in sublabel]
    height = len(label) * LABEL_LINE_H + len(sublabel) * SUBLABEL_LINE_H
    if node.sources:
        badge = source_badge_text(node.sources)
        widths.append(text_width(badge, SOURCE_BADGE_FONT_SIZE))
        height += int(SOURCE_BADGE_LINE_H)
    return ShapeText(label, sublabel, max(widths, default=0.0), height)


@dataclass(frozen=True)
class Table:
    """A header above groups of rows, each row split into aligned columns."""

    stereotype: str
    header_height: int
    header_padding: int
    groups: list[list[tuple[str, ...]]]
    column_x: list[float]
    width: float
    height: int


def _cell_width(text: str, font_size: float) -> float:
    """Measure one cell; runs of W and M would otherwise reach the next column."""
    return text_width(text, font_size) + 0.13 * font_size * sum(
        text.count(wide) for wide in "WM"
    )


def table_layout(node: Node) -> Table:
    """Measure an entity or class; rules separate its groups of rows."""
    rows: list[list[tuple[str, ...]]]
    if node.shape == "entity":
        rows = [
            [
                (", ".join(field.keys).upper(), field.name, field.type)
                for field in node.fields
            ]
        ]
    else:
        rows = [[(member,) for member in node.attributes]]
        rows.append([(member,) for member in node.methods])
    groups = [group for group in rows if group]

    column_x: list[float] = []
    right = float(TABLE_PADDING)
    for column in zip(*(row for group in groups for row in group), strict=True):
        is_key = node.shape == "entity" and not column_x
        font_size = TABLE_KEY_FONT_SIZE if is_key else TABLE_ROW_FONT_SIZE
        column_x.append(right)
        widest = max(_cell_width(cell, font_size) for cell in column)
        right += widest + _TABLE_COLUMN_GAP if widest else 0
    rows_width = right - _TABLE_COLUMN_GAP + TABLE_PADDING if column_x else 0

    stereotype = _STEREOTYPES.get(node.shape, "")
    header_widths = [
        text_width(node.label, NODE_LABEL_FONT_SIZE),
        text_width(node.sublabel, NODE_SUBLABEL_FONT_SIZE),
        text_width(stereotype, NODE_SUBLABEL_FONT_SIZE),
    ]
    header_height = 2 * _TABLE_HEADER_PADDING + LABEL_LINE_H
    header_height += SUBLABEL_LINE_H * (bool(stereotype) + bool(node.sublabel))
    if node.sources:
        badge = source_badge_text(node.sources)
        header_widths.append(text_width(badge, SOURCE_BADGE_FONT_SIZE))
        header_height += int(SOURCE_BADGE_LINE_H)

    padding = _TABLE_HEADER_PADDING
    if not groups and header_height < _MIN_HEIGHT:
        padding += (_MIN_HEIGHT - header_height) // 2
        header_height = _MIN_HEIGHT
    row_count = sum(len(group) for group in groups)
    rule_count = max(len(groups) - 1, 0)
    return Table(
        stereotype=stereotype,
        header_height=header_height,
        header_padding=padding,
        groups=groups,
        column_x=column_x,
        width=max(_MIN_TABLE_WIDTH, max(header_widths) + 2 * _PADDING_X, rows_width),
        height=header_height + row_count * TABLE_ROW_H + rule_count * TABLE_RULE_H,
    )


def node_size(
    node: Node, line_ends: Mapping[str, int], line_spacing: float
) -> tuple[int, int]:
    """Return a node's size from its text and the line ends on its busiest sides."""
    if node.shape == ICON_SHAPE:
        return NODE_W, node_height(node)

    def room(*sides: str) -> float:
        busiest = max(line_ends.get(side, 0) for side in sides)
        slack = _TABLE_SHIFT_ROOM if node.shape in TABLE_SHAPES and busiest > 1 else 0
        return 2 * PORT_GUTTER + max(busiest - 1, 0) * line_spacing + slack

    across, down = room("NORTH", "SOUTH"), room("EAST", "WEST")
    if node.shape in MARKER_SHAPES:
        size = _even(max(MARKER_SIZE, across, down))
        return size, size
    if node.shape in TABLE_SHAPES:
        table = table_layout(node)
        return _even(max(table.width, across)), _even(max(table.height, down))

    text = shape_text(node)
    if node.shape == "actor":
        height = ACTOR_FIGURE_H + ACTOR_TEXT_GAP + text.height
        return _even(max(ACTOR_FIGURE_W, text.width)), _even(height)
    if node.shape == "decision":
        # Text of w x h fits a diamond of W x H when w/W + h/H <= 1.
        text_w, text_h = text.width + _PADDING_X, text.height + 8
        height = max(_MIN_DECISION_HEIGHT, text_h * _DECISION_STRETCH, down)
        width = max(text_w / (1 - text_h / height), across)
        return _even(max(_MIN_WIDTH, width)), _even(height)

    side = {"data": DATA_SLANT, "subprocess": SUBPROCESS_BAR}.get(node.shape, 0)
    width = max(_MIN_WIDTH, text.width + 2 * _PADDING_X + 2 * side, across + 2 * side)
    return _even(width), _even(max(_MIN_HEIGHT, text.height + 2 * _PADDING_Y, down))


def _even(value: float) -> int:
    """Round up to an even size, so a shape's centre is a whole pixel."""
    return 2 * ceil(value / 2)


def terminal_radius(box: Box) -> float:
    """Return a terminal's corner radius: a full pill unless it is tall."""
    return min(box.h / 2, MAX_TERMINAL_RADIUS)


def side_range(node: Node, box: Box, side: str) -> tuple[float, float]:
    """Return the stretch of one side that lines may attach to."""
    if side in ("NORTH", "SOUTH"):
        low, high = box.x, box.x2
        inset = {ICON_SHAPE: (NODE_W - ICON) / 2, "data": DATA_SLANT}.get(node.shape, 0)
    else:
        low, high, inset = box.y, box.y2, 0
        if node.shape == ICON_SHAPE:
            high = box.y + ICON
    return low + inset + PORT_GUTTER, high - inset - PORT_GUTTER


def side_inset(node: Node, box: Box, side: str, axis: float) -> float:
    """Return how far inside its box a node's outline lies where a line meets it."""
    vertical = side in ("NORTH", "SOUTH")
    if node.shape == ICON_SHAPE:
        return 0 if vertical else (NODE_W - ICON) / 2
    half, depth = (box.w / 2, box.h / 2) if vertical else (box.h / 2, box.w / 2)
    offset = axis - (box.x + box.w / 2 if vertical else box.y + box.h / 2)
    if node.shape in ("decision", "choice"):
        return depth * abs(offset) / half
    if node.shape in ("start", "end"):
        return _arc_inset(depth, abs(offset))
    if node.shape == "terminal":
        radius = terminal_radius(box)
        beyond_flat = abs(offset) - (half - radius)
        return _arc_inset(radius, max(beyond_flat, 0))
    if node.shape == "data" and not vertical:
        # The top leans right, so the left side recedes upwards.
        lean = offset if side == "EAST" else -offset
        return DATA_SLANT * (0.5 + lean / box.h)
    return 0


def _arc_inset(radius: float, offset: float) -> float:
    return radius - sqrt(max(radius**2 - offset**2, 0))
