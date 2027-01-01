"""Checks that a theme keeps every drawn part visible."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from .diagnostics import SEVERITY_ERROR, SEVERITY_WARNING, Diagnostic
from .model import ICON_SHAPE, Block, Spec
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


def _drawn(spec: Spec) -> tuple[set[str], set[str]]:
    """Name the theme colours and backgrounds this diagram uses."""
    shapes = [node for node in spec.nodes if node.shape != ICON_SHAPE]
    tables = [node for node in shapes if node.shape in TABLE_SHAPES]
    framed = any(isinstance(step, Block) for step in spec.steps)
    line_types = {
        edge.type if edge.type in spec.theme.lines else "default" for edge in spec.edges
    }
    used = {
        "text": True,
        "muted": True,
        "detail": framed or len(line_types) > 1,
        "badge": any(node.sources for node in spec.nodes)
        or any(edge.sources for edge in spec.edges),
        "node": any(n.color == spec.theme.node and not n.highlight for n in shapes),
        "accent": any(node.highlight for node in spec.nodes),
        "zone": bool(spec.zones),
    }
    names = {name for name, drawn in used.items() if drawn}
    names |= {"line" if kind == "default" else f"{kind} line" for kind in line_types}
    behind = {
        "canvas": True,
        "surface": bool(shapes),
        "header": bool(tables) or framed,
        "highlight": any(node.highlight for node in shapes),
        "highlighted header": any(node.highlight for node in tables),
    }
    return names, {name for name, drawn in behind.items() if drawn}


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
}


def _check_theme_colors(spec: Spec) -> Iterator[Diagnostic]:
    names, backgrounds = _drawn(spec)
    for pair in theme_pairs(spec.theme):
        if pair.readable or pair.name not in names or pair.behind not in backgrounds:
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
            pairs = [
                Pair("color", node.color, "canvas", theme.canvas, LINE_CONTRAST),
                Pair("color", node.color, "surface", theme.surface, LINE_CONTRAST),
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
