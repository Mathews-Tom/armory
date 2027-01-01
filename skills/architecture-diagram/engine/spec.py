"""YAML specification parsing and authored-input diagnostics."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from math import isfinite
from typing import Any

import yaml

from .connectors import COUNT_GLYPHS
from .diagnostics import Diagnostic, SEVERITY_ERROR
from .model import (
    ARCHITECTURE,
    DIAGRAM_LINES,
    DIAGRAM_SHAPES,
    MARKER_SHAPES,
    RELATION_TYPES,
    SEQUENCE,
    SINGLE_BLOCKS,
    SPLIT_BLOCKS,
    Block,
    Edge,
    Field,
    Node,
    Section,
    SourceReference,
    Spec,
    Step,
    Zone,
)
from .theme import THEME_COLORS, THEMES, Theme, customised, is_hex


class SpecError(ValueError):
    """A spec the renderer cannot answer with a coded diagnostic."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        super().__init__(diagnostic.message)
        self.diagnostic = diagnostic


def _json_safe(value: object, inside: tuple[int, ...] = ()) -> object:
    """Convert an authored YAML value to one a JSON receipt can carry."""
    if value is None or isinstance(value, (str, int)):
        return value
    if isinstance(value, float) and isfinite(value):
        return value
    if isinstance(value, (dict, list, tuple)):
        if id(value) in inside:
            return "(contains itself)"
        inside = (*inside, id(value))
        if isinstance(value, dict):
            return {str(key): _json_safe(item, inside) for key, item in value.items()}
        return [_json_safe(item, inside) for item in value]
    return str(value)


def _spec_error(
    code: str,
    message: str,
    subject: dict[str, object] | None = None,
    evidence: dict[str, object] | None = None,
    supported_fixes: tuple[str, ...] = (),
) -> SpecError:
    return SpecError(
        Diagnostic(
            code=code,
            severity=SEVERITY_ERROR,
            message=message,
            subject={key: _json_safe(item) for key, item in (subject or {}).items()},
            evidence={key: _json_safe(item) for key, item in (evidence or {}).items()},
            supported_fixes=supported_fixes,
        )
    )


_NOT_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


class _SpecLoader(yaml.SafeLoader):
    """Read names and labels as written, so `label: yes` stays the text "yes"."""

    _TEXT_FIELDS = frozenset(
        (
            "id",
            "label",
            "sublabel",
            "title",
            "from",
            "to",
            "zone",
            "parent",
            "name",
            "type",
            "references",
            "from_count",
            "to_count",
        )
    )
    _TEXT_LISTS = frozenset(("sources", "attributes", "methods"))
    _TYPED_TAGS = frozenset(
        f"tag:yaml.org,2002:{kind}" for kind in ("bool", "int", "float", "timestamp")
    )

    def construct_scalar(self, node: yaml.ScalarNode | yaml.MappingNode) -> str:
        value = str(super().construct_scalar(node))
        if _NOT_XML.search(value):
            raise yaml.constructor.ConstructorError(
                problem="text holds a control character, which SVG cannot store",
                problem_mark=node.start_mark,
            )
        return value

    def construct_mapping(
        self, node: yaml.MappingNode, deep: bool = False
    ) -> dict[object, object]:
        self.flatten_mapping(node)
        node.value = [(key, self._as_text(key, value)) for key, value in node.value]
        mapping: dict[object, object] = super().construct_mapping(node, deep)
        return mapping

    def _as_text(self, key: yaml.Node, value: yaml.Node) -> yaml.Node:
        if not isinstance(key, yaml.ScalarNode):
            return value
        if key.value in self._TEXT_LISTS and isinstance(value, yaml.SequenceNode):
            items = [self._scalar_text(item) for item in value.value]
            return yaml.SequenceNode(value.tag, items, value.start_mark, value.end_mark)
        return self._scalar_text(value) if key.value in self._TEXT_FIELDS else value

    def _scalar_text(self, value: yaml.Node) -> yaml.Node:
        # A new node, because an alias can share this one with a typed field.
        if value.tag not in self._TYPED_TAGS:
            return value
        return yaml.ScalarNode(
            "tag:yaml.org,2002:str", value.value, value.start_mark, value.end_mark
        )


def _text_or(raw: dict[str, Any], field_name: str, default: str) -> str:
    """Return a text field, treating a blank `label:` like a missing one."""
    value = raw.get(field_name)
    return default if value is None else str(value)


_SOURCE_REVISION = re.compile(r"[0-9a-fA-F]{40}\Z")


def _source_error(
    code: str,
    message: str,
    subject: dict[str, object],
    evidence: dict[str, object],
    supported_fixes: tuple[str, ...],
) -> SpecError:
    return _spec_error(code, message, subject, evidence, supported_fixes)


def _parse_sources(data: dict[str, object]) -> list[SourceReference]:
    raw_sources = data.get("sources", [])
    if not isinstance(raw_sources, list):
        raise _source_error(
            "source/invalid-declarations",
            "`sources` must be a YAML list",
            {"sources": raw_sources},
            {"type": type(raw_sources).__name__},
            ("declare source references as a YAML list",),
        )

    sources: list[SourceReference] = []
    source_ids: set[str] = set()
    for raw in raw_sources:
        if not isinstance(raw, dict):
            raise _source_error(
                "source/invalid-declaration",
                "each source declaration must be a mapping",
                {"source": raw},
                {"type": type(raw).__name__},
                ("declare `id`, `revision`, `path`, and `lines` for every source",),
            )

        source_id = raw.get("id")
        if (
            not isinstance(source_id, str)
            or not source_id
            or source_id.strip() != source_id
        ):
            raise _source_error(
                "source/invalid-id",
                "source declarations require a non-blank string `id`",
                {"source": source_id},
                {"id": source_id},
                ("set `id` to a non-blank string without surrounding whitespace",),
            )
        if source_id in source_ids:
            raise _source_error(
                "source/duplicate-id",
                f"duplicate source id: {source_id!r}",
                {"source": source_id},
                {"id": source_id},
                ("give every source declaration a unique `id`",),
            )

        revision = raw.get("revision")
        if (
            not isinstance(revision, str)
            or _SOURCE_REVISION.fullmatch(revision) is None
        ):
            raise _source_error(
                "source/invalid-revision",
                f"source {source_id!r} requires a 40-character hexadecimal `revision`",
                {"source": source_id},
                {"revision": revision},
                ("set `revision` to a full 40-character Git object id",),
            )

        path = raw.get("path")
        path_parts = path.split("/") if isinstance(path, str) else []
        if (
            not isinstance(path, str)
            or not path
            or path.strip() != path
            or path.startswith("/")
            or "\\" in path
            or ":" in path
            or any(part in ("", ".", "..") for part in path_parts)
        ):
            raise _source_error(
                "source/invalid-path",
                f"source {source_id!r} requires a relative POSIX `path`",
                {"source": source_id},
                {"path": path},
                ("use a non-empty relative POSIX path without `.` or `..` segments",),
            )

        lines = raw.get("lines")
        if (
            not isinstance(lines, list)
            or len(lines) != 2
            or any(
                not isinstance(line, int) or isinstance(line, bool) for line in lines
            )
        ):
            raise _source_error(
                "source/invalid-lines",
                f"source {source_id!r} requires `lines: [start, end]` with integers",
                {"source": source_id},
                {"lines": lines},
                ("set `lines` to two integer line numbers",),
            )
        start_line, end_line = lines
        if start_line < 1 or end_line < start_line:
            raise _source_error(
                "source/invalid-line-range",
                f"source {source_id!r} has an invalid inclusive line range",
                {"source": source_id},
                {"lines": lines},
                ("use positive line numbers with start less than or equal to end",),
            )

        source_ids.add(source_id)
        sources.append(
            SourceReference(
                id=source_id,
                revision=revision,
                path=path,
                lines=(start_line, end_line),
            )
        )
    return sources


def _parse_source_attachments(
    raw: dict[str, object],
    subject: dict[str, object],
    source_ids: set[str],
) -> tuple[str, ...]:
    attachments = raw.get("sources", [])
    if not isinstance(attachments, list):
        raise _source_error(
            "source/invalid-attachments",
            "`sources` attachments must be a YAML list",
            subject,
            {"sources": attachments, "type": type(attachments).__name__},
            ("list zero or more declared source ids under `sources`",),
        )

    parsed: list[str] = []
    for source_id in attachments:
        if (
            not isinstance(source_id, str)
            or not source_id
            or source_id.strip() != source_id
        ):
            raise _source_error(
                "source/invalid-attachment",
                "source attachments must be non-blank string ids",
                subject,
                {"source": source_id},
                ("reference a declared source id",),
            )
        if source_id in parsed:
            raise _source_error(
                "source/duplicate-attachment",
                f"source {source_id!r} is attached more than once",
                subject,
                {"source": source_id},
                ("list each source id at most once per node or edge",),
            )
        if source_id not in source_ids:
            raise _source_error(
                "source/unknown-attachment",
                f"source attachment {source_id!r} is not declared",
                subject,
                {"source": source_id, "known_sources": sorted(source_ids)},
                ("declare the source under top-level `sources`",),
            )
        parsed.append(source_id)
    return tuple(parsed)


def _parse_shape(raw: dict[str, object], diagram_type: str) -> str:
    """Return a node's shape, rejecting fields its diagram type cannot draw."""
    allowed = DIAGRAM_SHAPES[diagram_type]
    shape = raw.get("shape", allowed[0])
    if shape not in allowed:
        raise _spec_error(
            "spec/invalid-shape",
            f"node {raw['id']!r} has shape {shape!r}, "
            f"which type {diagram_type!r} does not draw",
            subject={"node": raw["id"]},
            evidence={"shape": shape, "allowed_shapes": list(allowed)},
            supported_fixes=(
                f"set `shape` to one of: {', '.join(allowed)}",
                "set the top-level `type` to the diagram this shape belongs to",
            ),
        )
    undrawn: tuple[str, ...] = ()
    if diagram_type != ARCHITECTURE:
        undrawn = ("service",)
    if shape in MARKER_SHAPES:
        undrawn += ("label", "sublabel", "sources")
    if diagram_type != "erd":
        undrawn += ("fields",)
    if diagram_type != "class":
        undrawn += ("attributes", "methods")
    for field_name in undrawn:
        if raw.get(field_name):
            raise _spec_error(
                "spec/undrawn-field",
                f"node {raw['id']!r} sets {field_name!r}, "
                f"which shape {shape!r} does not draw",
                subject={"node": raw["id"]},
                evidence={"field": field_name, "shape": shape},
                supported_fixes=(
                    f"drop `{field_name}`",
                    "put the text on a connection or a neighbouring node",
                    "set the top-level `type` to the diagram this field belongs to",
                ),
            )
    return str(shape)


_KEYS = ("pk", "fk", "uk")
_FIELD_PROPERTIES = ("name", "type", "key", "references")
_CLASS_COUNT = re.compile(r"\*|\d{1,9}(\.\.(\d{1,9}|\*))?")


def _member_error(
    node_id: str, field_name: str, member: object, *fixes: str
) -> SpecError:
    return _spec_error(
        "spec/invalid-member",
        f"node {node_id!r} has an entry in `{field_name}` that cannot be read: "
        f"{member!r}",
        subject={"node": node_id, "field": field_name},
        evidence={"entry": member},
        supported_fixes=fixes,
    )


def _member_list(raw: dict[str, Any], field_name: str) -> list[object]:
    members = raw.get(field_name)
    if members is None:
        return []
    if not isinstance(members, list):
        raise _member_error(
            raw["id"], field_name, members, f"write `{field_name}` as a YAML list"
        )
    return members


def _parse_fields(raw: dict[str, Any]) -> tuple[Field, ...]:
    fields: list[Field] = []
    for member in _member_list(raw, "fields"):
        example = "write it as `{name: customer_id, type: uuid, key: fk}`"
        if (
            not isinstance(member, dict)
            or not _text_or(member, "name", "").strip()
            or any(
                member.get(name) is not None and not isinstance(member[name], str)
                for name in ("name", "type", "references")
            )
        ):
            raise _member_error(raw["id"], "fields", member, example)
        unknown = sorted(str(key) for key in member if key not in _FIELD_PROPERTIES)
        if unknown:
            raise _member_error(
                raw["id"],
                "fields",
                member,
                f"drop {', '.join(unknown)}; a field has {', '.join(_FIELD_PROPERTIES)}",
            )
        keys = member.get("key")
        if keys is None:
            keys = []
        elif isinstance(keys, str):
            keys = [keys]
        if not isinstance(keys, list) or any(key not in _KEYS for key in keys):
            raise _member_error(
                raw["id"],
                "fields",
                member,
                "set `key` to pk, fk, uk, or a list of them",
            )
        references = None
        if member.get("references"):
            entity, dot, column = str(member["references"]).rpartition(".")
            if not (entity and dot and column):
                raise _member_error(
                    raw["id"],
                    "fields",
                    member,
                    "write `references` as `entity_id.field_name`",
                )
            references = (entity, column)
        if any(field.name == member["name"] for field in fields):
            raise _member_error(
                raw["id"],
                "fields",
                member,
                "give every field of an entity its own name",
            )
        fields.append(
            Field(
                name=str(member["name"]),
                type=_text_or(member, "type", ""),
                keys=tuple(keys),
                references=references,
            )
        )
    return tuple(fields)


def _parse_members(raw: dict[str, Any], field_name: str) -> tuple[str, ...]:
    members = _member_list(raw, field_name)
    for member in members:
        if not isinstance(member, str) or not member.strip():
            raise _member_error(
                raw["id"],
                field_name,
                member,
                'quote it, as in `"+id: UUID"`: YAML reads an unquoted `:` as a mapping',
            )
    return tuple(str(member) for member in members)


def _parse_line_type(raw: dict[str, Any], diagram_type: str) -> str:
    allowed = DIAGRAM_LINES.get(diagram_type, ())
    line_type = _text_or(raw, "type", allowed[0] if allowed else "default")
    if allowed:
        valid = line_type in allowed
        fix = f"set the edge's `type` to one of: {', '.join(allowed)}"
    else:
        owners = [name for name, lines in DIAGRAM_LINES.items() if line_type in lines]
        valid = not owners
        fix = f"set the top-level `type` to {' or '.join(owners)} to draw this line"
    if not valid:
        raise _spec_error(
            "spec/invalid-edge-type",
            f"edge {raw['from']!r}->{raw['to']!r} has type {line_type!r}, "
            f"which type {diagram_type!r} does not draw",
            subject={"from": raw["from"], "to": raw["to"]},
            evidence={"type": line_type, "allowed_types": list(allowed)},
            supported_fixes=(fix,),
        )
    return line_type


def _parse_count(raw: dict[str, Any], field_name: str, diagram_type: str) -> str:
    """Return how many objects one end of a line stands for."""
    count = _text_or(raw, field_name, "").replace(" ", "")
    if not count:
        return ""
    subject = {"from": raw["from"], "to": raw["to"], "field": field_name}
    if diagram_type not in RELATION_TYPES:
        raise _spec_error(
            "spec/undrawn-field",
            f"edge {raw['from']!r}->{raw['to']!r} sets {field_name!r}, "
            f"which type {diagram_type!r} does not draw",
            subject=subject,
            evidence={"field": field_name, "value": count},
            supported_fixes=(
                f"drop `{field_name}`",
                "set the top-level `type` to `erd` or `class`",
            ),
        )
    if diagram_type == "erd":
        valid, expected = count in COUNT_GLYPHS, ", ".join(COUNT_GLYPHS)
    else:
        low, _, high = count.partition("..")
        valid = _CLASS_COUNT.fullmatch(count) is not None and (
            high in ("", "*") or int(low) <= int(high)
        )
        expected = "a number, a range such as 0..1 or 2..5, or 0..*"
    if not valid:
        raise _spec_error(
            "spec/invalid-count",
            f"edge {raw['from']!r}->{raw['to']!r} has {field_name} {count!r}",
            subject=subject,
            evidence={"value": count},
            supported_fixes=(f"set `{field_name}` to {expected}",),
        )
    return count


_MAX_BLOCK_DEPTH = 6


def _block_error(message: str, entry: object, *fixes: str) -> SpecError:
    return _spec_error(
        "spec/invalid-block",
        message,
        evidence={"entry": entry},
        supported_fixes=fixes,
    )


@dataclass
class _StepParser:
    """Read `edges`: a flat list of connections, or messages with nested blocks."""

    diagram_type: str
    node_ids: set[str]
    source_ids: set[str]
    edges: list[Edge] = field(default_factory=list)

    def parse(self, entries: object, depth: int = 0) -> tuple[Step, ...]:
        if depth > _MAX_BLOCK_DEPTH:
            raise _block_error(
                f"blocks are nested more than {_MAX_BLOCK_DEPTH} deep",
                None,
                "split the diagram, or flatten the innermost block",
            )
        if not isinstance(entries, list) or not all(
            isinstance(entry, dict) for entry in entries
        ):
            raise _spec_error(
                "spec/invalid-edge",
                "`edges` must be a YAML list of mappings",
                evidence={"edges": entries},
                supported_fixes=("write each entry as `{from: a, to: b}`",),
            )
        steps: list[Step] = []
        for entry in entries:
            # Other types ignore unknown keys, so `block` beside `from` is one there.
            if "block" in entry and (
                self.diagram_type == SEQUENCE or "from" not in entry
            ):
                steps.append(self._parse_block(entry, depth))
            else:
                steps.append(len(self.edges))
                self.edges.append(self._parse_edge(entry))
        return tuple(steps)

    def _parse_edge(self, raw: dict[str, Any]) -> Edge:
        ends = raw.get("from"), raw.get("to")
        if not all(isinstance(end, str) and end in self.node_ids for end in ends):
            raise _spec_error(
                "spec/unknown-edge-node",
                f"edge references unknown node: {raw}",
                evidence={"edge": raw, "known_nodes": sorted(self.node_ids)},
                supported_fixes=(
                    "point `from` and `to` at existing node ids",
                    "declare the missing node under `nodes`",
                ),
            )
        return Edge(
            src=raw["from"],
            dst=raw["to"],
            id=raw.get("id"),
            label=_text_or(raw, "label", ""),
            type=_parse_line_type(raw, self.diagram_type),
            src_count=_parse_count(raw, "from_count", self.diagram_type),
            dst_count=_parse_count(raw, "to_count", self.diagram_type),
            sources=_parse_source_attachments(
                raw,
                {"edge": raw.get("id", {"from": raw["from"], "to": raw["to"]})},
                self.source_ids,
            ),
        )

    def _parse_block(self, raw: dict[str, Any], depth: int) -> Block:
        kind = raw["block"]
        if self.diagram_type != SEQUENCE:
            raise _block_error(
                f"type {self.diagram_type!r} does not draw a {kind!r} block",
                raw,
                "set the top-level `type: sequence`",
            )
        if kind in SINGLE_BLOCKS:
            self._require_keys(raw, ("block", "label", "edges"), kind)
            return Block(kind, (self._parse_section(raw, kind, depth),))
        if kind not in SPLIT_BLOCKS:
            raise _block_error(
                f"unknown block {kind!r}",
                raw,
                f"set `block` to one of: {', '.join(SPLIT_BLOCKS + SINGLE_BLOCKS)}",
            )
        self._require_keys(raw, ("block", "sections"), kind)
        sections = raw.get("sections")
        if (
            not isinstance(sections, list)
            or len(sections) < 2
            or not all(isinstance(section, dict) for section in sections)
        ):
            raise _block_error(
                f"block {kind!r} needs `sections`, a list of two or more",
                raw,
                "give each section a `label` and its own `edges`",
                "use `block: opt` for a single condition",
            )
        for section in sections:
            self._require_keys(section, ("label", "edges"), f"{kind} section")
        return Block(
            kind,
            tuple(self._parse_section(section, kind, depth) for section in sections),
        )

    def _parse_section(self, raw: dict[str, Any], kind: str, depth: int) -> Section:
        label = raw.get("label")
        if label is not None and not isinstance(label, str):
            raise _block_error(
                f"block {kind!r} has a label that is not text: {label!r}",
                label,
                "write `label` as quoted text",
            )
        if not raw.get("edges"):
            raise _block_error(
                f"block {kind!r} has a section without messages",
                raw,
                "list its messages under `edges`",
                "drop the section; use `block: opt` when one of two branches is empty",
            )
        return Section((label or "").strip(), self.parse(raw["edges"], depth + 1))

    def _require_keys(
        self, raw: dict[str, Any], known: tuple[str, ...], name: object
    ) -> None:
        unknown = sorted(str(key) for key in raw if key not in known)
        if unknown:
            raise _block_error(
                f"block {name!r} cannot hold {', '.join(unknown)}",
                raw,
                f"use only {', '.join(known)}",
            )


def _is_id(value: object) -> bool:
    return isinstance(value, str) and bool(value)


def _entries(data: dict[str, Any], name: str) -> list[dict[str, Any]]:
    """Return a top-level list of mappings; a blank one counts as empty."""
    entries = data.get(name) or []
    if not isinstance(entries, list) or not all(
        isinstance(entry, dict) for entry in entries
    ):
        raise _spec_error(
            "spec/invalid-entries",
            f"`{name}` must be a YAML list of mappings",
            evidence={name: entries},
            supported_fixes=(f"write each entry of `{name}` as `{{id: name}}`",),
        )
    return entries


# Whatever SVG reads as a colour, without characters that could end the attribute.
_COLOR = re.compile(r"#(?:[0-9a-fA-F]{3,4}){1,2}|[a-zA-Z]+(?:\([0-9.,%/ ]+\))?")
_QUOTE_COLOR = 'quote it, as in `"#8C4FFF"`: YAML reads an unquoted `#` as a comment'


def _parse_color(raw: dict[str, Any], theme: Theme) -> str:
    if "color" not in raw:
        return theme.node
    color = raw["color"]
    if not isinstance(color, str) or not _COLOR.fullmatch(color):
        raise _spec_error(
            "spec/invalid-color",
            f"node {raw['id']!r} has color {color!r}",
            subject={"node": raw["id"]},
            evidence={"color": color},
            supported_fixes=(_QUOTE_COLOR, "drop `color` to use the theme's own"),
        )
    return color


def _parse_theme(data: dict[str, Any]) -> Theme:
    raw = data.get("theme")
    if raw is None:
        raw = "light"
    settings = {"base": raw} if isinstance(raw, str) else raw
    known = f"`theme` is {' or '.join(THEMES)}, or a mapping of `base` and colours"
    if not isinstance(settings, dict):
        raise _spec_error(
            "spec/invalid-theme",
            f"unknown theme: {raw!r}",
            evidence={"theme": raw},
            supported_fixes=(known,),
        )
    colors = {key: value for key, value in settings.items() if key != "base"}
    base = settings.get("base", "light")
    unknown = sorted(str(key) for key in colors if key not in THEME_COLORS)
    if not isinstance(base, str) or base not in THEMES or unknown:
        raise _spec_error(
            "spec/invalid-theme",
            f"theme has an unknown {'colour ' + ', '.join(unknown) if unknown else f'base {base!r}'}",
            evidence={"theme": raw},
            supported_fixes=(known, f"the colours are {', '.join(THEME_COLORS)}"),
        )
    for name, color in colors.items():
        if not is_hex(color):
            raise _spec_error(
                "spec/invalid-theme",
                f"theme colour {name!r} is {color!r}, not #RRGGBB",
                evidence={"color": color},
                supported_fixes=(_QUOTE_COLOR,),
            )
    return customised(THEMES[base], colors) if colors else THEMES[base]


def load_spec(text: str) -> Spec:
    """Parse and validate one authored YAML specification."""
    try:
        data = yaml.load(text, Loader=_SpecLoader) or {}
    except (yaml.YAMLError, RecursionError) as exc:
        raise _spec_error(
            "spec/invalid-yaml",
            f"spec is not valid YAML: {exc}",
            supported_fixes=(
                "quote text that contains `?`, `:`, `#`, or brackets",
                "fix the indentation or punctuation at the reported line",
            ),
        ) from exc
    if not isinstance(data, dict) or not data.get("nodes"):
        raise _spec_error(
            "spec/no-nodes",
            "spec has no nodes",
            supported_fixes=("add at least one entry under `nodes`",),
        )

    provider: Any = data.get("provider", "generic")
    profile = data.get("profile")
    if profile not in (None, "deployment-ownership"):
        raise _spec_error(
            "spec/unknown-profile",
            f"unknown profile: {profile!r}",
            evidence={"profile": profile},
            supported_fixes=(
                "omit `profile` for the default visual-only validation",
                "set `profile: deployment-ownership`",
            ),
        )

    diagram_type = data.get("type", ARCHITECTURE)
    if not isinstance(diagram_type, str) or diagram_type not in DIAGRAM_SHAPES:
        raise _spec_error(
            "spec/unknown-type",
            f"unknown diagram type: {diagram_type!r}",
            evidence={"type": diagram_type, "known_types": list(DIAGRAM_SHAPES)},
            supported_fixes=(f"set `type` to one of: {', '.join(DIAGRAM_SHAPES)}",),
        )
    if profile is not None and diagram_type != ARCHITECTURE:
        raise _spec_error(
            "spec/profile-type-mismatch",
            f"profile {profile!r} applies to architecture diagrams, "
            f"not to type {diagram_type!r}",
            evidence={"profile": profile, "type": diagram_type},
            supported_fixes=("drop `profile`", "set `type: architecture`"),
        )

    if diagram_type == SEQUENCE and data.get("direction") is not None:
        raise _spec_error(
            "spec/undrawn-field",
            "a sequence diagram has a fixed direction: participants side by side, "
            "time down the page",
            evidence={"field": "direction", "value": data["direction"]},
            supported_fixes=("drop `direction`",),
        )

    theme = _parse_theme(data)
    sources = _parse_sources(data)
    source_ids = {source.id for source in sources}

    node_ids: set[str] = set()
    nodes = []
    for raw in _entries(data, "nodes"):
        if not _is_id(raw.get("id")):
            raise _spec_error(
                "spec/node-missing-id",
                f"node missing id: {raw}",
                evidence={"node": raw},
                supported_fixes=("give the node a unique `id`",),
            )
        for field_name in ("external", "storage", "highlight"):
            value = raw.get(field_name, False)
            if not isinstance(value, bool):
                raise _spec_error(
                    "spec/invalid-node-boolean",
                    f"node {raw['id']!r} field {field_name!r} must be boolean",
                    subject={"node": raw["id"]},
                    evidence={"field": field_name, "value": value},
                    supported_fixes=(
                        f"set `{field_name}` to true or false without quotes",
                    ),
                )

        if raw["id"] in node_ids:
            raise _spec_error(
                "spec/duplicate-node-id",
                f"duplicate node id: {raw['id']}",
                subject={"node": raw["id"]},
                supported_fixes=(
                    "rename one of the nodes so every `id` is unique",
                    "delete the duplicate node entry",
                ),
            )
        node_ids.add(raw["id"])
        shape = _parse_shape(raw, diagram_type)
        nodes.append(
            Node(
                id=raw["id"],
                label=""
                if shape in MARKER_SHAPES
                else _text_or(raw, "label", raw["id"]),
                shape=shape,
                fields=_parse_fields(raw),
                attributes=_parse_members(raw, "attributes"),
                methods=_parse_members(raw, "methods"),
                service=raw.get("service"),
                sublabel=_text_or(raw, "sublabel", ""),
                zone=raw.get("zone"),
                color=_parse_color(raw, theme),
                provider=raw.get("provider", provider),
                owner=raw.get("owner"),
                external=raw.get("external", False),
                storage=raw.get("storage", False),
                highlight=raw.get("highlight", False),
                sources=_parse_source_attachments(raw, {"node": raw["id"]}, source_ids),
            )
        )

    zone_ids: set[str] = set()
    zones = []
    for raw in _entries(data, "zones"):
        if not _is_id(raw.get("id")):
            raise _spec_error(
                "spec/zone-missing-id",
                f"zone missing id: {raw}",
                evidence={"zone": raw},
                supported_fixes=("give the zone a unique `id`",),
            )
        zone_ids.add(raw["id"])
        kind = raw.get("kind", "generic")
        if kind not in ("generic", "region", "security"):
            raise _spec_error(
                "spec/invalid-zone-kind",
                f"zone {raw['id']!r} has invalid kind {kind!r}",
                subject={"zone": raw["id"]},
                evidence={
                    "kind": kind,
                    "allowed_kinds": ["generic", "region", "security"],
                },
                supported_fixes=(
                    "omit `kind` for a visual-only generic zone",
                    "set `kind` to `generic`, `region`, or `security`",
                ),
            )

        zones.append(
            Zone(
                id=raw["id"],
                label=_text_or(raw, "label", raw["id"]),
                parent=raw.get("parent"),
                kind=kind,
            )
        )
    for node in nodes:
        if node.zone is not None and not (_is_id(node.zone) and node.zone in zone_ids):
            raise _spec_error(
                "spec/unknown-zone",
                f"node {node.id!r} references unknown zone {node.zone!r}",
                subject={"node": node.id},
                evidence={"zone": node.zone, "known_zones": sorted(zone_ids)},
                supported_fixes=(
                    "declare the zone under `zones`",
                    "point the node's `zone` at an existing zone id",
                    "drop the node's `zone` field",
                ),
            )
    for zone in zones:
        if zone.parent is not None and not (
            _is_id(zone.parent) and zone.parent in zone_ids
        ):
            raise _spec_error(
                "spec/unknown-zone-parent",
                f"zone {zone.id!r} references unknown parent {zone.parent!r}",
                subject={"zone": zone.id},
                evidence={"parent": zone.parent, "known_zones": sorted(zone_ids)},
                supported_fixes=(
                    "declare the parent zone under `zones`",
                    "point `parent` at an existing zone id",
                    "drop `parent` to make this a top-level zone",
                ),
            )
        if zone.parent == zone.id:
            raise _spec_error(
                "spec/zone-self-parent",
                f"zone {zone.id!r} cannot be its own parent",
                subject={"zone": zone.id},
                supported_fixes=(
                    "drop `parent` to make this a top-level zone",
                    "point `parent` at the enclosing zone",
                ),
            )

    parser = _StepParser(diagram_type, node_ids, source_ids)
    steps = parser.parse(data.get("edges") or [])

    return Spec(
        title=_text_or(data, "title", ""),
        type=diagram_type,
        direction=_text_or(
            data, "direction", "TB" if diagram_type in ("flowchart", "class") else "LR"
        ).upper(),
        provider=provider,
        nodes=nodes,
        zones=zones,
        edges=parser.edges,
        profile=profile,
        sources=sources,
        steps=steps,
        theme=theme,
    )
