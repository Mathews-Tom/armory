"""Checks that a theme keeps every drawn part visible."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from .diagnostics import SEVERITY_ERROR, SEVERITY_WARNING, Diagnostic
from .model import (
    DIAGRAM_LINES,
    ICON_SHAPE,
    MARKER_SHAPES,
    Block,
    Node,
    Spec,
)
from .shapes import TABLE_SHAPES
from .theme import LIGHT, THEME_COLORS, Theme, contrast

TEXT_CONTRAST = 4.5
LINE_CONTRAST = 3.0
# White icons on the lightest colour in the provider tables reach 1.5.
ICON_CONTRAST = 1.4
MAX_HIGHLIGHTS = 2


@dataclass(frozen=True)
class Pair:
    """A theme colour, the one behind it, and the contrast they need."""

    name: str
    color: str
    behind: str
    background: str
    needed: float

    @property
    def readable(self) -> bool:
        return contrast(self.color, self.background) >= self.needed


def theme_pairs(theme: Theme) -> Iterator[Pair]:
    """Yield every combination of theme colours some diagram can draw."""
    highlight = theme.paint(theme.node, True)
    backgrounds = {
        "canvas": theme.canvas,
        "surface": theme.surface,
        "header": theme.header,
        "highlight": highlight.fill,
        "highlighted header": highlight.header,
    }
    for behind, background in backgrounds.items():
        plain = behind in ("canvas", "surface")
        small = TEXT_CONTRAST if plain else LINE_CONTRAST
        yield Pair("text", theme.text, behind, background, TEXT_CONTRAST)
        yield Pair("muted", theme.muted, behind, background, small)
        yield Pair("badge", theme.badge, behind, background, small)
        if plain:
            yield Pair("node", theme.node, behind, background, LINE_CONTRAST)
            yield Pair("accent", theme.accent, behind, background, LINE_CONTRAST)
    canvas = ("canvas", theme.canvas)
    yield Pair("detail", theme.detail, *canvas, TEXT_CONTRAST)
    yield Pair("zone", theme.zone, *canvas, LINE_CONTRAST)
    for edge_type, color in theme.lines.items():
        name = "line" if edge_type == "default" else f"{edge_type} line"
        yield Pair(name, color, *canvas, LINE_CONTRAST)
    # draw.io fills zones and tells their kinds apart by color.
    for kind, (fill, outline) in theme.zone_kinds.items():
        yield Pair(f"{kind} zone", outline, "zone fill", fill, LINE_CONTRAST)


def _outline_backgrounds(node: Node) -> tuple[str, ...]:
    """Name what lies on either side of a shape's outline."""
    return ("canvas",) if node.shape == "start" else ("canvas", "surface")


def _drawn_for_node(node: Node, theme: Theme) -> Iterator[tuple[str, str]]:
    """Yield each theme colour a node draws, with the background it is drawn on."""
    place = "highlight" if node.highlight else "surface"
    if node.shape in (ICON_SHAPE, "actor"):
        place = "canvas"
    elif node.shape in TABLE_SHAPES:
        place = "highlighted header" if node.highlight else "header"
    if node.shape not in MARKER_SHAPES:
        yield "text", place
    if node.sublabel or node.shape in ("interface", "enum"):
        yield "muted", place
    if node.sources:
        yield "badge", place
    if node.fields or node.attributes or node.methods:
        yield "text", "surface"
    if any(field.type for field in node.fields):
        yield "muted", "surface"
    if node.shape == ICON_SHAPE:
        if node.highlight:
            yield "accent", "canvas"
    elif node.highlight or node.color == theme.node:
        name = "accent" if node.highlight else "node"
        yield from ((name, behind) for behind in _outline_backgrounds(node))


def _drawn(spec: Spec) -> Iterator[tuple[str, str]]:
    """Yield each theme colour the diagram draws, with the background behind it."""
    if spec.title:
        yield "text", "canvas"
    for node in spec.nodes:
        yield from _drawn_for_node(node, spec.theme)
    for zone in spec.zones:
        yield "zone", "canvas"
        yield f"{zone.kind} zone", "zone fill"
    for edge in spec.edges:
        known = edge.type in spec.theme.lines and edge.type != "default"
        yield f"{edge.type} line" if known else "line", "canvas"
        if edge.sources:
            yield "badge", "canvas"
    if any(isinstance(step, Block) for step in spec.steps):
        yield "text", "header"
        yield "muted", "canvas"
        yield "detail", "canvas"
    if spec.type not in DIAGRAM_LINES and len({edge.type for edge in spec.edges}) > 1:
        yield "detail", "canvas"


def _low_contrast(
    subject: dict[str, object], name: str, pair: Pair, *fixes: str
) -> Diagnostic:
    ratio = contrast(pair.color, pair.background)
    return Diagnostic(
        code="theme/low-contrast",
        severity=SEVERITY_ERROR,
        message=(
            f"{name} {pair.color} is hard to see on {pair.behind} {pair.background}: "
            f"contrast {ratio:.1f}, needs {pair.needed:g}"
        ),
        subject=subject,
        evidence={
            "color": pair.color,
            "background": pair.background,
            "contrast": round(ratio, 2),
            "minimum": pair.needed,
        },
        supported_fixes=(
            *fixes,
            "use a built-in theme: `theme: light` or `theme: dark`",
        ),
    )


# What an author sets to change a colour or background without a key of its own.
_SET_BY = {
    "detail": "text",
    "highlight": "accent",
    "highlighted header": "accent",
    "generic zone": "zone",
    "region zone": "zone",
    "security zone": "zone",
    "zone fill": "canvas",
}


def _check_theme_colors(spec: Spec) -> Iterator[Diagnostic]:
    drawn = set(_drawn(spec))
    for pair in theme_pairs(spec.theme):
        if pair.readable or (pair.name, pair.behind) not in drawn:
            continue
        keys = [_SET_BY.get(name, name) for name in (pair.name, pair.behind)]
        keys = list(dict.fromkeys(key for key in keys if key in THEME_COLORS))
        fix = f"change {' or '.join(f'`{key}`' for key in keys)} under `theme`"
        subject: dict[str, object] = {"theme": pair.name, "on": pair.behind}
        yield _low_contrast(subject, pair.name, pair, fix)


def _check_node_colors(spec: Spec) -> Iterator[Diagnostic]:
    """Check each node's own colour, and the white icon drawn on its tile."""
    theme = spec.theme
    for node in spec.nodes:
        if node.shape == ICON_SHAPE:
            if node.provider == "azure" and node.service:
                continue  # Azure icons bring their own colours
            pairs = [Pair("icon", theme.icon, "tile", node.color, ICON_CONTRAST)]
        elif node.highlight or node.color == theme.node:
            continue
        else:
            backgrounds = {"canvas": theme.canvas, "surface": theme.surface}
            pairs = [
                Pair("color", node.color, behind, backgrounds[behind], LINE_CONTRAST)
                for behind in _outline_backgrounds(node)
            ]
        for pair in pairs:
            if not pair.readable:
                name = f"{pair.name} of node {node.id!r}"
                fix = (
                    "set the node's `color`, or `node` under `theme`, to another color"
                )
                yield _low_contrast({"node": node.id}, name, pair, fix)
                break


def check_theme(spec: Spec) -> list[Diagnostic]:
    """Report colours that vanish into their background and overused highlights.

    The default theme is not checked, so specs that predate themes keep rendering.
    """
    findings: list[Diagnostic] = []
    if spec.theme != LIGHT:
        findings += _check_theme_colors(spec)
        findings += _check_node_colors(spec)
    highlighted = [node.id for node in spec.nodes if node.highlight]
    if len(highlighted) > MAX_HIGHLIGHTS:
        findings.append(
            Diagnostic(
                code="theme/too-many-highlights",
                severity=SEVERITY_WARNING,
                message=(
                    f"{len(highlighted)} nodes are highlighted; past "
                    f"{MAX_HIGHLIGHTS} nothing stands out"
                ),
                subject={"nodes": highlighted},
                evidence={"count": len(highlighted), "maximum": MAX_HIGHLIGHTS},
                supported_fixes=(
                    "keep `highlight` on the one or two nodes the diagram is about",
                    "group the nodes in a zone instead",
                ),
            )
        )
    return findings
