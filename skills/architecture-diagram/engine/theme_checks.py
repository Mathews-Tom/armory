"""Checks that a theme keeps every drawn part visible."""

from __future__ import annotations

from collections.abc import Iterator

from .diagnostics import SEVERITY_ERROR, SEVERITY_WARNING, Diagnostic
from .model import ICON_SHAPE, Spec
from .theme import LIGHT, Theme, contrast, is_hex

TEXT_CONTRAST = 4.5
LINE_CONTRAST = 3.0
MAX_HIGHLIGHTS = 2


def theme_pairs(theme: Theme) -> Iterator[tuple[str, str, str, str, float]]:
    """Yield each colour with the one behind it, by name, and the ratio it needs."""
    highlight = theme.paint(theme.node, True)
    backgrounds = {
        "canvas": theme.canvas,
        "surface": theme.surface,
        "header": theme.header,
        "highlight": highlight.fill,
        "highlighted header": highlight.header,
    }
    for name, background in backgrounds.items():
        yield "text", theme.text, name, background, TEXT_CONTRAST
        small = TEXT_CONTRAST if name in ("canvas", "surface") else LINE_CONTRAST
        yield "muted", theme.muted, name, background, small
    yield "text", theme.detail, "canvas", theme.canvas, TEXT_CONTRAST
    for name in ("canvas", "surface"):
        yield "node", theme.node, name, backgrounds[name], LINE_CONTRAST
        yield "accent", theme.accent, name, backgrounds[name], LINE_CONTRAST
    yield "zone", theme.zone, "canvas", theme.canvas, LINE_CONTRAST
    for edge_type, color in theme.lines.items():
        name = "line" if edge_type == "default" else f"{edge_type} line"
        yield name, color, "canvas", theme.canvas, LINE_CONTRAST


def _low_contrast(
    subject: dict[str, object],
    name: str,
    color: str,
    behind: str,
    background: str,
    needed: float,
) -> Diagnostic:
    ratio = contrast(color, background)
    return Diagnostic(
        code="theme/low-contrast",
        severity=SEVERITY_ERROR,
        message=(
            f"{name} {color} is hard to see on {behind} {background}: "
            f"contrast {ratio:.1f}, needs {needed:g}"
        ),
        subject=subject,
        evidence={
            "color": color,
            "background": background,
            "contrast": round(ratio, 2),
            "minimum": needed,
        },
        supported_fixes=(
            f"make {name} lighter or darker, away from {background}",
            "use a built-in theme: `theme: light` or `theme: dark`",
        ),
    )


def check_theme(spec: Spec) -> list[Diagnostic]:
    """Report colours that vanish into their background and overused highlights.

    The default theme is not checked against authored node colours, so specs that
    predate themes keep rendering.
    """
    findings: list[Diagnostic] = []
    theme = spec.theme
    if theme != LIGHT:
        for name, color, behind, background, needed in theme_pairs(theme):
            if contrast(color, background) < needed:
                subject: dict[str, object] = {"theme": name, "on": behind}
                findings.append(
                    _low_contrast(subject, name, color, behind, background, needed)
                )
        for node in spec.nodes:
            if node.highlight and node.shape != ICON_SHAPE:
                continue  # drawn in the accent colour
            if node.color == theme.node or not is_hex(node.color):
                continue
            if contrast(node.color, theme.canvas) < LINE_CONTRAST:
                findings.append(
                    _low_contrast(
                        {"node": node.id},
                        f"node {node.id!r}",
                        node.color,
                        "canvas",
                        theme.canvas,
                        LINE_CONTRAST,
                    )
                )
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
