# Spec Format

The input to `python3 -m engine` is a small YAML file. This is the complete schema — every field, its type, default, and what happens when it's omitted or wrong.

## Top level

```yaml
type: architecture | flowchart | state | erd | class | sequence   # optional, default architecture
title: string              # optional; omit for no title bar
direction: LR | TB         # optional, default LR (TB when type is flowchart or class); an error when type is sequence
provider: aws | azure | gcp | generic   # optional, default generic — sets the default for nodes that omit their own provider
theme: light | dark         # optional, default light; or a mapping, see Themes
profile: deployment-ownership            # optional; opt-in deployment validation
sources: [...]              # optional authored source declarations
zones: [...]                # optional
nodes: [...]                 # required, at least one
edges: [...]                 # optional
```

`direction` controls the layout axis: `LR` ranks flow left-to-right (use for request/data-flow diagrams — most architecture diagrams), `TB` ranks flow top-to-bottom (use for hierarchical or layered diagrams — network topology, layered architectures).

Text fields are read as written: `label: yes`, `label: 404` and `id: 1` stay text. Quote a label inside `{...}` when it contains `?`, `:`, `,`, `#` or brackets, as in `{id: paid, label: "Paid in full?"}`. Text that breaks the YAML is a `spec/invalid-yaml` error.

### Themes

`theme: dark` draws every diagram type, and its draw.io companion, on a dark background. To use your own colors, give a mapping:

```yaml
theme:
  base: dark              # light (default) or dark; supplies the colors you leave out
  canvas: "#101418"
  accent: "#FFB020"
```

| Color | Used for |
|---|---|
| `canvas` | Background |
| `surface` | Inside of shapes and tables |
| `header` | Table headers and block names |
| `text`, `muted` | Names and rows; second lines, field types and block frames |
| `node` | Nodes without their own `color` |
| `line` | `default` connections, and every line of an erd, class or sequence diagram |
| `zone` | Zone outline and title |
| `accent` | Highlighted nodes |

Colors here and in a node's `color` are `#RGB` or `#RRGGBB`, always in quotes: YAML reads an unquoted `#` as a comment. The colors of the other connection types and the font come from the base theme. In draw.io, a `zone` color replaces the separate colors of region and security zones.

With any theme but `light`, `theme/low-contrast` blocks delivery when a color the diagram uses is too close to its background:

| Contrast | Needed by |
|---|---|
| 4.5 | `text`; `muted` and source badges on `canvas` and `surface` |
| 3 | Connections and their labels, zones, outlines and key names, `accent`, and `muted` and source badges on a table header or highlight |
| 1.4 | The white icon or initial on its tile, so every color in the service tables passes |

`highlight: true` draws a node in the accent color: a ring around an icon, or a colored outline and tint for any other shape. It changes no sizes or positions. More than two highlights is a `theme/too-many-highlights` warning.

### Diagram types

`type` decides which `shape` values a node may use. The first one listed is the default.

| `type` | `shape` | Drawn as | Use for |
|---|---|---|---|
| `architecture` | `icon` | Icon with text below | A component; never needs to be set |
| `flowchart` | `process` | Rectangle | A step |
| | `decision` | Diamond | A question; needs two or more ways out, each labelled |
| | `terminal` | Pill | Where the flow begins or ends |
| | `data` | Parallelogram | Input or output |
| | `subprocess` | Rectangle with side bars | A step described elsewhere |
| `state` | `state` | Rounded rectangle | A state |
| | `start` | Filled dot | The initial state |
| | `end` | Ringed dot | A final state |
| | `choice` | Small diamond | A transition that depends on a condition; labelled like a decision |
| `erd` | `entity` | Table of fields | A database table or entity |
| `class` | `class` | Table of attributes and methods | A class |
| | `interface` | Table marked «interface» | An interface |
| | `abstract` | Table with an italic name | An abstract class |
| | `enum` | Table marked «enumeration» | A fixed set of values, listed under `attributes` |
| `sequence` | `participant` | Rectangle above a lifeline | A service, component or system that exchanges messages |
| | `actor` | Stick figure above a lifeline | A person |

Flowchart and state nodes and sequence participants grow to fit their `label` and `sublabel`, which wrap between words. Entities and classes grow to fit their longest row. `color` sets the outline unless the node is highlighted. Only architecture nodes have an icon, so `service` is an error elsewhere, as are `label`, `sublabel` and `sources` on `start`, `end` and `choice`. `profile` applies to architecture diagrams only.

Zones group steps, states, tables, classes or participants, for example by team, database schema or package. A connection always joins two nodes, never a zone.

Flowcharts and state diagrams also get blocking `flow/*` checks: labelled and distinct branches, no connection into a `start` or out of an `end`, and every node reachable. Reachability starts from `start` nodes, or from `terminal` nodes with a way out. A diagram with neither is treated as an excerpt and not checked for it.

### Entity-relationship diagrams

```yaml
type: erd
nodes:
  - id: customers
    fields:
      - {name: id, type: uuid, key: pk}
      - {name: email, type: text, key: uk}
  - id: orders
    fields:
      - {name: id, type: uuid, key: pk}
      - {name: customer_id, type: uuid, key: fk, references: customers.id}
edges:
  - {from: customers, to: orders, label: places, from_count: 1, to_count: 0..*}
```

A field has a `name` and optionally a `type`, a `key` (`pk`, `fk`, `uk`, or a list such as `[pk, fk]`) and `references`, written as `entity_id.field_name`. `references` is checked but not drawn: the relationship line shows it.

Every relationship needs both counts. `from_count` says how many `from` entities belong to one `to` entity, and `to_count` the reverse. The example reads: one customer places zero or more orders. Counts are drawn as crow's feet:

| Count | Meaning |
|---|---|
| `1` | Exactly one |
| `0..1` | Zero or one |
| `1..*` | One or more |
| `0..*` | Zero or more |

Blocking checks: both counts are set, each `references` names an existing field, a relationship connects the two entities, and the referenced end allows at most one. Model a many-to-many relationship through an entity that holds both keys.

### Class diagrams

```yaml
type: class
nodes:
  - {id: order, label: Order, attributes: ["-id: UUID"], methods: ["+total(): Money"]}
  - {id: line, label: OrderLine}
  - {id: method, label: PaymentMethod, shape: interface}
  - {id: card, label: CardPayment}
edges:
  - {from: order, to: line, type: composition, from_count: 1, to_count: 1..*}
  - {from: order, to: method, type: dependency, label: pays with}
  - {from: card, to: method, type: realization}
```

`attributes` and `methods` are lists of text, drawn as written. Quote each one: YAML reads an unquoted `+id: UUID` as a mapping, which is a `spec/invalid-member` error.

The edge `type` sets the line and its ending:

| `type` | `from` | `to` | Drawn as |
|---|---|---|---|
| `association` (default) | Class that knows the other | Known class | Open arrow |
| `dependency` | Class that uses the other | Used class | Dashed, open arrow |
| `inheritance` | Child | Parent | Hollow triangle at the parent |
| `realization` | Implementing class | Interface | Dashed, hollow triangle at the interface |
| `aggregation` | Whole | Part that can exist alone | Hollow diamond at the whole |
| `composition` | Whole | Part that cannot | Filled diamond at the whole |

A parent is placed before its children, so it is on top in a `TB` diagram, whatever other lines connect them. Only zones that depend on each other in both directions can prevent this. `from_count` and `to_count` are optional and written next to each end: a number, a range such as `2..5`, or `0..*`. Quote a lone `"*"`.

Blocking checks: a class implements an interface through `realization` and any other parent through `inheritance`, neither has counts, and no class inherits from itself.

### Sequence diagrams

```yaml
type: sequence
nodes:
  - {id: user, label: Customer, shape: actor}
  - {id: api, label: Order API}
  - {id: bank, label: Bank}
edges:
  - {from: user, to: api, label: Place order}
  - block: loop
    label: up to 3 times
    edges:
      - {from: api, to: bank, label: Charge card}
      - {from: bank, to: api, label: result, type: reply}
  - block: alt
    sections:
      - label: accepted
        edges:
          - {from: api, to: user, label: Order confirmed, type: reply}
      - label: declined
        edges:
          - {from: api, to: user, label: Card declined, type: reply}
```

`nodes` are the participants, drawn from left to right in the order listed. `edges` are the messages, drawn from top to bottom in the order listed. Participants of one zone are drawn next to each other, even when they are listed apart. Connecting a participant to itself draws its own work. Long labels wrap. This type has no `direction`.

The edge `type` says who waits:

| `type` | Meaning | Drawn as |
|---|---|---|
| `call` (default) | The sender waits for an answer | Filled arrow |
| `reply` | The answer to an earlier `call` | Dashed, open arrow |
| `async` | The sender carries on | Open arrow |

A participant is drawn as active, with a bar on its lifeline, from a `call` to its `reply`. A call without a reply draws no bar, and neither does a call to itself.

A `block` takes the place of a message and frames the messages inside it:

| `block` | Use for | Written with |
|---|---|---|
| `alt` | One of several branches | `sections`, two or more, each with its condition as `label` and its own `edges` |
| `par` | Branches that run at the same time | `sections`, two or more; `label` is optional |
| `opt` | Messages that run only under a condition | `label` and `edges` |
| `loop` | Repeated messages | `label`, such as the exit condition, and `edges` |

Blocks can be nested, up to six inside one another. A block needs at least one message in every section, so write a branch where nothing happens as `opt`.

Blocking checks: every `reply` answers an open `call` in the opposite direction, every section of an `alt`, `opt` or `loop` has a condition, and no two sections of an `alt` share one. Each section of an `alt` can answer a call made before the block. A `reply` after the block can answer it too, for when no branch applied. A call that a `loop` leaves open can be answered more than once.

### Deployment ownership profile

`profile: deployment-ownership` enables blocking checks over facts explicitly authored in the YAML. Omitting `profile` keeps the default visual-only behavior unchanged. The profile never derives an owner, a storage role, a region, or a boundary mechanism from labels, service slugs, or layout.

With the profile enabled, declare at least one `kind: region` zone and one `kind: security` zone. Every node must resolve through its zone ancestry to exactly one region; every `kind: security` zone and its member nodes must resolve to one region. Every non-external node requires a non-blank `owner`. Mark storage explicitly with `storage: true`; those nodes must be inside a security zone. An edge whose endpoints have different security-zone membership requires a non-blank `label` naming its crossing mechanism.

The zone-kind enum is `generic` (the default), `region`, and `security`. `generic` remains decorative; the profile only enforces the facts above when explicitly enabled.

## `sources`

Source declarations record authored evidence without changing rendering or `compare` results. Every attachment on a node or edge must name one declaration.

```yaml
sources:
  - id: src-api             # required, unique non-blank string
    revision: 0123...cdef   # required, full 40-character hexadecimal Git object id
    path: src/api.py        # required, non-empty relative POSIX path
    lines: [41, 73]         # required, positive inclusive start and end lines
```

`path` cannot be absolute or contain `.` or `..` segments. `lines` must contain exactly two integer values, with `start >= 1` and `end >= start`. This schema declares references only; it does not read a repository or verify that an object, path, or line range exists.

## `nodes`

```yaml
nodes:
  - id: string          # required, unique across the whole spec
    label: string        # optional, defaults to id
    sublabel: string      # optional, second line under label (protocol, environment, etc.)
    shape: string          # optional, see Diagram types
    fields: [...]          # erd only, see Entity-relationship diagrams
    attributes: [...]      # class only, see Class diagrams
    methods: [...]         # class only
    service: string        # optional, architecture only, icon cache slug
    provider: string        # optional, overrides the top-level provider for this node
    zone: string             # optional, id of the zone this node belongs to
    color: "#RRGGBB"          # optional, defaults to the theme's node color: the icon square's fill, or the outline
    highlight: boolean        # optional, default false; draws the node in the theme's accent color
    owner: string             # required for non-external nodes under deployment-ownership
    external: boolean         # optional, default false; external nodes do not require owner
    storage: boolean          # optional, default false; true requires a security zone under deployment-ownership
    sources: [src-api]       # optional declared source ids, each at most once
```

`service` is the exact cache slug from `references/services-aws.yaml`, `references/services-azure.yaml`, or `references/services-gcp.yaml` (cloud providers) or `references/icons-generic.md` (`provider: generic`) — not a free-text service name. A `service` slug with no matching cache entry is a blocking `icon/not-found` error. A node with no `service` set at all renders a labeled placeholder (a colored square with the label's first letter) silently — that's the correct default for a component with no natural icon, not an error.

## `zones`

```yaml
zones:
  - id: string          # required, unique
    label: string          # optional, defaults to id
    parent: string           # optional, id of an enclosing zone — omit for a top-level zone
    kind: generic | region | security   # optional, default generic
```

Every zone must have at least one member node (directly assigned via that node's `zone` field) or at least one child zone (another zone whose `parent` points to it). An empty zone — no members, no children — is a spec error, not a warning; fix the spec rather than working around it.

Nesting is unlimited depth via `parent`. A zone's rendered box is the bounding box of everything inside it (member nodes' positions plus child zones' boxes) with padding and a label header — you don't set zone size or position; the layout engine computes it from what's actually inside.

Zones never overlap unless one is nested in the other, and a node outside a zone is never drawn inside it. The order of `nodes` does not affect this.

## `edges`

```yaml
edges:
  - id: string          # optional for rendering; required, unique, and stable for `compare`
    from: string        # required, a node id
    to: string            # required, a node id
    label: string           # optional
    type: realtime | batch | event | control | default   # optional, default "default"
    from_count: string      # erd and class only; required for erd
    to_count: string        # erd and class only; required for erd
    sources: [src-api]       # optional declared source ids, each at most once
```

An edge referencing a node id that doesn't exist in `nodes` is a spec error. Edges do not need to respect zone boundaries — a node inside a zone can connect to one outside it freely; the router treats zones as a purely visual grouping, not a routing constraint.

Under `profile: deployment-ownership`, a labeled cross-security-zone edge names the mechanism used at that boundary. The profile rejects an empty or whitespace-only label; it does not infer one from `type`, a service name, or endpoint labels.

In a class or sequence diagram, `type` takes the values under Class diagrams or Sequence diagrams instead. An erd has one kind of line, so leave `type` out. For every other diagram, `type` drives both the connector's color/style and whether a legend renders — see the connection type table in `SKILL.md`. Cycles are fine: a loop starts at the node nothing else leads into, or at its first entry in `nodes`, and the connection that closes it is routed back around the diagram. Zones that connect in both directions form a loop too, so one of those connections runs backwards even when no single node repeats.

## Compare two specifications

Run `python3 -m engine compare base.yaml head.yaml` to emit a deterministic JSON receipt. It matches nodes by their authored `id` and edges by their authored `id`; rendering hashes, generated geometry, labels-as-identifiers, and endpoint-pair matching never participate.
Each node or edge is `added`, `removed`, `unchanged`, or has one or more statuses from disjoint authored field groups: node semantic fields produce `changed`, node `zone` produces `moved`, edge semantic fields (`label`, `type`, `from_count`, `to_count`, `block`) produce `changed`, and edge endpoints (`from`, `to`) produce `rerouted`. In a sequence diagram, `block` names the blocks around a message, as in `alt [paid] > loop [retry]`, and a message that moved up or down is `reordered`, with the message before it in each specification under `/after` when the two differ. `changed_fields` records the exact JSON-pointer paths and before/after authored values.

The theme, like `title` and `direction`, is not compared, and a new theme changes no node that leaves `color` out.

Every receipt includes this limitation: `Authored specification only; no runtime impact, causality, risk, or merge safety is inferred.`

## Verify authored source references

Run `python3 -m engine validate --verify-sources spec.yaml --json` to fail closed unless every declared source names a local Git commit, a blob at the declared path, and an in-bounds inclusive line range. Verification starts from the spec file's directory and requires that checkout to have an `origin` remote; detached HEAD is valid because declarations name immutable commits.

Verification uses only direct local Git object reads. It neither copies source bytes into command output nor performs remote lookups. The verifier accepts uppercase Git object ids and records canonical lowercase ids internally. A tree path, binary blob, absent commit/path, or range beyond the blob's line count is a coded error.

`python3 -m engine deliver --verify-sources spec.yaml -o diagram.svg --json` additionally writes `diagram.sources.json`. The sidecar records the verified source ids, canonical commit ids, paths, inclusive line ranges, line counts, a credential-redacted origin URL, verification time, and the delivered SVG digest. It never stores source bytes or a local repository path. Verified SVG groups carry sorted `data-source-ids` metadata, a local `<title>`, and an editable `VERIFIED SRC n` count badge. A caught write or replacement failure restores the previous SVG/sidecar pair; abrupt process termination between two replacements is not crash-atomic.

## What the renderer computes for you (don't set these)

There is deliberately no `x`, `y`, `width`, or `height` field anywhere in the spec. Layout — node positions, zone boxes, connector routes and label positions — is computed by the pinned ELK layered algorithm (`engine/elk.py`), or by `engine/sequence.py` for sequence diagrams, so the same spec always produces the same drawing. This is a deliberate design choice: prior art in this space asks the model to compute pixel coordinates by hand and self-check them against a long list of prose rules ("no edge crosses an unrelated icon," "align nodes so edges are straight"). That's fragile. Author the graph structure; let the code place it.

## Minimal valid spec

```yaml
nodes:
  - id: a
  - id: b
edges:
  - {from: a, to: b}
```

This is a complete, valid spec — `title` and `direction` fall back to their defaults, both nodes render as placeholders (no `service` set), and the single edge uses the `default` type with no legend. Every other example in `SKILL.md`'s "Common patterns" section builds up from this shape.

## Errors vs. warnings

`commands.py` distinguishes two severities, both printed to stderr:

- **`error:`** — the spec itself is invalid (missing required field, duplicate id, edge/zone reference to a nonexistent id, empty zone, zone cycle), or the drawing would misstate it: an unresolved icon slug, overlapping node or zone boxes, a node drawn inside a zone it does not belong to, or a label that does not fit or is covered by a node. Nothing is delivered; exit code 1. Fix the spec.
- **`warning:`** — the spec parsed fine and a diagram was produced, but something in it needs attention (a route crossing another route or running past an unrelated node, or a label too close to a line). Exit code 0 under `--quality standard`; `--quality showcase` turns these into errors. Read every warning; don't treat "it produced a file" as "it's done."
