"""The colours every diagram type and both output formats share."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

_HEX = re.compile(r"#(?:[0-9a-fA-F]{3}){1,2}")
_HIGHLIGHT_TINT = 0.1
_HIGHLIGHT_HEADER_TINT = 0.18
_ZONE_TINT = 0.08


@dataclass(frozen=True)
class Paint:
    """How one node is drawn, highlighted or not."""

    stroke: str
    fill: str
    header: str
    width: float


@dataclass(frozen=True)
class Theme:
    """Named colours; `lines` holds one per connection type."""

    canvas: str
    surface: str
    header: str
    text: str
    detail: str
    muted: str
    node: str
    zone: str
    accent: str
    badge: str
    lines: Mapping[str, str]
    # Zone fill and outline in draw.io, per zone kind.
    zone_kinds: Mapping[str, tuple[str, str]]
    # Drawn on coloured icon tiles, which look the same in every theme.
    icon: str = "#FFFFFF"

    def line(self, edge_type: str) -> str:
        return self.lines.get(edge_type, self.lines["default"])

    def paint(self, color: str, highlight: bool) -> Paint:
        if not highlight:
            return Paint(color, self.surface, self.header, 1.5)
        return Paint(
            self.accent,
            mix(self.surface, self.accent, _HIGHLIGHT_TINT),
            mix(self.surface, self.accent, _HIGHLIGHT_HEADER_TINT),
            2.5,
        )


def _rgb(color: str) -> tuple[int, int, int]:
    digits = color[1:] if len(color) == 7 else "".join(2 * c for c in color[1:])
    red, green, blue = (int(digits[i : i + 2], 16) for i in (0, 2, 4))
    return red, green, blue


def mix(color: str, other: str, share: float) -> str:
    """Blend `share` of one colour into another."""
    channels = zip(_rgb(color), _rgb(other), strict=True)
    return "#" + "".join(f"{round(a + (b - a) * share):02X}" for a, b in channels)


def is_hex(color: object) -> bool:
    return isinstance(color, str) and _HEX.fullmatch(color) is not None


def contrast(color: str, other: str) -> float:
    """Return the WCAG contrast ratio of two colours, from 1 to 21."""

    def luminance(value: str) -> float:
        linear = [
            c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
            for c in (channel / 255 for channel in _rgb(value))
        ]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    low, high = sorted((luminance(color), luminance(other)))
    return (high + 0.05) / (low + 0.05)


LIGHT = Theme(
    canvas="#FAFAF8",
    surface="#FFFFFF",
    header="#EEF1F5",
    text="#1F2937",
    detail="#374151",
    muted="#6B7280",
    node="#3A3A3A",
    zone="#8C4FFF",
    accent="#DB2777",
    badge="#047857",
    lines={
        "realtime": "#2563EB",
        "batch": "#DC2626",
        "event": "#16A34A",
        "control": "#D97706",
        "default": "#5A6C86",
    },
    zone_kinds={
        "generic": ("#F5F3FF", "#7C3AED"),
        "region": ("#EFF6FF", "#2563EB"),
        "security": ("#ECFDF5", "#059669"),
    },
)
DARK = Theme(
    canvas="#0F172A",
    surface="#1E293B",
    header="#334155",
    text="#F1F5F9",
    detail="#CBD5E1",
    muted="#A3B1C6",
    node="#7C8BA1",
    zone="#A78BFA",
    accent="#F472B6",
    badge="#34D399",
    lines={
        "realtime": "#60A5FA",
        "batch": "#F87171",
        "event": "#4ADE80",
        "control": "#FBBF24",
        "default": "#94A3B8",
    },
    zone_kinds={
        "generic": ("#1B2037", "#A78BFA"),
        "region": ("#15223B", "#60A5FA"),
        "security": ("#12263A", "#34D399"),
    },
)
THEMES = {"light": LIGHT, "dark": DARK}
# The colours a spec may replace.
THEME_COLORS = (
    "canvas",
    "surface",
    "header",
    "text",
    "muted",
    "node",
    "line",
    "zone",
    "accent",
)


def customised(base: Theme, colors: Mapping[str, str]) -> Theme:
    """Replace some colours of a theme, and the ones that follow from them."""
    fields: dict[str, Any] = {
        name: color for name, color in colors.items() if name != "line"
    }
    if "text" in colors:
        fields["detail"] = colors["text"]
    theme = replace(base, **fields)
    backgrounds = (theme.canvas, theme.surface, theme.header)
    zone = colors.get("zone")
    outlines = {kind: zone or stroke for kind, (_, stroke) in base.zone_kinds.items()}
    outlines["generic"] = theme.zone
    return replace(
        theme,
        badge=max(
            (LIGHT.badge, DARK.badge),
            key=lambda badge: min(contrast(badge, color) for color in backgrounds),
        ),
        lines={**base.lines, "default": colors.get("line", base.lines["default"])},
        zone_kinds={
            kind: (mix(theme.canvas, stroke, _ZONE_TINT), stroke)
            for kind, stroke in outlines.items()
        },
    )
