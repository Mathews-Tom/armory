---
name: diagram
description: 'Draw polished diagrams as fully editable SVG, with an optional draw.io file: architecture with official AWS, Azure and GCP icons, flowcharts, state, sequence, entity-relationship and UML class diagrams. A layout engine places everything, and checks catch overlaps and broken logic. Triggers on: "draw a diagram", "architecture diagram", "system diagram", "infra diagram", "deployment diagram", "AWS diagram", "Azure diagram", "GCP diagram", "flowchart", "state diagram", "sequence diagram", "ERD", "database schema diagram", "class diagram", "UML diagram", "data flow diagram", "dependency diagram", "org chart". Use when a user wants a clean static diagram to edit later in Figma, Illustrator, Inkscape or draw.io. NOT for hand-drawn or whiteboard sketches or ML model diagrams, use tldraw. NOT for interactive diagrams, use static-web-artifacts-builder. NOT for data charts, use chart-clarity. NOT for architecture reviews, use architecture-reviewer.'
metadata:
  version: 4.0.0
  category: visualization
  tags: [diagram, architecture, flowchart, sequence-diagram, erd, uml, svg, drawio, aws, azure, gcp]
  difficulty: intermediate
  phase: build
---

# Diagram Generator

Turns a small YAML spec into a standalone, fully editable `.svg`: deterministic layout, connections routed around nodes, real `<text>` labels, and official AWS, Azure and GCP icons or a generic set. `deliver --emit drawio` adds an editable `.drawio` companion. The SVG holds no raster images and no `<use>` clones; the draw.io file uses independently editable cells with local icon data and no remote image, external URL, or provider stencil dependency.

## When to use this

| Situation | Use this skill? |
|---|---|
| A diagram of boxes, arrows and groups, of any type below | **Yes** |
| "I need to edit this diagram afterward in Figma or draw.io" | **Yes** |
| Hand-drawn or whiteboard-style sketch, or an ML model diagram with tensor shapes | No — use `tldraw` |
| Mermaid source, for example in a README | No — write the Mermaid directly |
| Interactive or click-through diagram | No — use `static-web-artifacts-builder` |
| Animated diagram | No — use `animate` |
| Data chart, plot, or dashboard | No — use `chart-clarity` |
| Reviewing or critiquing an existing architecture | No — use `architecture-reviewer` |
| Single-frame concept illustration with no components/connections | No — use `concept-to-image` |

## Pick the type

| The user wants to show | `type` |
|---|---|
| Systems, services, networks, cloud infrastructure | `architecture` (default) |
| Steps and decisions | `flowchart` |
| Data moving between steps and stores | `flowchart` with `data` shapes, `direction: LR` |
| An org chart, a tree, or dependencies between packages or teams | `flowchart` with plain boxes |
| The states something can be in, and what changes them | `state` |
| Who sends what to whom, in order | `sequence` |
| Database tables, keys and relationships | `erd` |
| Classes, interfaces and inheritance | `class` |

Gantt charts, timelines, mind maps and swimlanes are not supported. Say so, and offer the closest type above or another skill.

## Prerequisites

Run the following commands from this skill directory (`skills/diagram` in a checkout).

- `python3` with `pyyaml` installed (`uv run --with pyyaml python3 -m engine ...` if not already available).
- **Node.js** on `PATH`, for layout of every type except `sequence`. Layout uses the ELK engine (`elkjs`, one pinned file). Install it once per machine:

  ```bash
  python3 -m engine.fetch_layout    # ~1.6 MB, no npm needed
  ```

  The download is checked against a pinned digest and kept in `~/.cache/armory/layout-engine` (or under `$XDG_CACHE_HOME`). It is verified again on every run, and rendering never uses the network.
- **Cloud-provider icons need a one-time, per-machine network fetch.** Icons are never bundled in this skill; their providers publish diagram-use terms, so this skill records each provider's source and terms in the local cache rather than redistributing icon assets. The first time a diagram needs a given provider's icons, run:

  ```bash
  python3 -m engine.fetch_icons --provider aws    # ~5s, 1037 icons
  python3 -m engine.fetch_icons --provider gcp    # ~5s, 297 icons
  python3 -m engine.fetch_icons --provider azure  # ~60s, 704 icons
  # or: --provider all
  ```

  This builds a local cache (default `~/.cache/armory/cloud-icons`, override with `--cache-dir` or `$XDG_CACHE_HOME`) pinned to a specific `jgraph/drawio` commit, so output is reproducible. Each rendered cloud icon is verified against its manifest SHA-256 digest; `icon/digest-mismatch` fails closed and requires the provider cache to be rebuilt with `python3 -m engine.fetch_icons --provider <provider> --force`. Subsequent renders reuse the verified cache — no network needed after the first fetch per provider. `provider: generic` needs no fetch at all; it uses the bundled hand-drawn icon set in `references/icons-generic.md`.

## Workflow

1. **Parse** the user's request and pick the type: nodes, groups (zones — VPC/Region/Resource Group/Subnet, a schema, a team), connections, and any cloud provider.
2. **Resolve services to icons** for an `architecture` diagram; other types have none. For each cloud component, read `references/services-aws.yaml`, `references/services-azure.yaml`, or `references/services-gcp.yaml` (whichever matches its provider) — or `references/icons-generic.md` for non-cloud — and note the exact slug to use as that node's `service` field. If a service genuinely has no icon in that provider's set (documented per-provider in each table), either pick the closest sibling category or leave `service` unset — the renderer falls back to a labeled placeholder rather than a wrong icon.
3. **Ensure the layout engine is installed, and the icon cache is warm** for every provider used (see Prerequisites). `provider: generic` needs no icon cache.
4. **Author the spec** — a small YAML file per `references/spec-format.md`: `type`, `title`, `direction` (`LR`/`TB`), `zones` (with `parent` for nesting), `nodes`, and `edges`. Start from the example of that type under Common patterns.
5. **Validate without writing an artifact:**
   ```bash
   python3 -m engine validate spec.yaml --quality showcase --json
   ```
   The receipt contains exact spec and candidate-artifact SHA-256 digests, validation counts, quality profile, composition status, and coded diagnostics. `validate` never touches an output path.
   For declared `sources`, add `--verify-sources`; it fail-closes against local Git commits, blobs, and inclusive line ranges from the spec's checkout. It requires an `origin` remote and never copies source content or contacts a remote service.
   Use `--layout-json` instead of `--json` when an agent needs the exact emitted node boxes, zone membership and boxes, routed edge waypoints, and edge-label rectangles for review. It also never writes SVG output.
6. **Deliver only a clean candidate:**
   ```bash
   python3 -m engine deliver spec.yaml -o diagram.svg --quality showcase --emit drawio --json
   ```
   `deliver` stages the exact spec and candidate SVG beside the target, then atomically replaces every requested output only after every check passes. `--emit drawio` also delivers `diagram.drawio`; the JSON receipt's top-level `artifacts` list records the path, SHA-256, and byte count for each committed file. With `--verify-sources`, it atomically delivers `diagram.svg`, `diagram.drawio`, and `diagram.sources.json`; the SVG and draw.io output carry local `VERIFIED SRC n` badges, while the sidecar binds verified references to the delivered SVG digest. Caught write or replacement failures restore the prior bundle; process termination between replacements is outside that rollback contract.
   Dense graphs, such as two apps that both use the same two libraries, have crossings that no spec change removes. When only `composition/*` findings remain and their fixes do not apply, deliver with `--quality standard` and name them.
7. **Look at the drawing before handoff.** Clean checks do not prove that a diagram reads well or says the right thing.
   ```bash
   python3 -m engine preview diagram.svg -o /tmp/diagram-preview.png
   ```
   Open the PNG with your image-viewing tool and check:
   1. Every component and connection the user asked for is there, and nothing else is.
   2. Each arrow points the right way, and each label sits beside its own line.
   3. All text is readable, and nothing covers anything else. If the command reports a scale below `1x`, crop to a part before judging small text.
   4. The eye lands on the point of the diagram. If it does not, highlight one or two nodes or split the diagram.

   Fix problems in the spec, never in the SVG, then deliver and look again. After three rounds, hand over the best version and name what is still wrong. If you cannot view images or no converter is installed, tell the user that nobody has looked at the drawing.
8. **Review a draw.io companion before handoff:**
   1. Open `diagram.drawio` in draw.io.
   2. Confirm that zones, nodes, edges, and edge labels select independently. In an architecture diagram, so do each node's icon and label. A flowchart or state node is one native shape: double-click it to edit its text. An entity or class is a list whose rows select and edit separately. A sequence participant is a native lifeline that carries its activation bars, and a block is a native frame.
   3. Move an edge label and save. The output preserves authored structure and initial computed placement; it does not promise round-trip SVG bytes or manual-route preservation.
9. **Compare authored revisions when needed:**
   ```bash
   python3 -m engine compare base.yaml head.yaml
   ```
   `compare` emits a JSON receipt keyed only by authored node and edge ids. It reports added, removed, changed, moved, and rerouted entities with exact field paths. Its mandatory limitation is: `Authored specification only; no runtime impact, causality, risk, or merge safety is inferred.`
10. **Output** the final `.svg` and requested `.drawio` companion to the working directory or user-specified path. Mention the icon-cache prerequisite only if this was the first render for a given provider.

## Spec fields at a glance

Full schema and worked examples: `references/spec-format.md`. Summary:

```yaml
title: string
type: architecture | flowchart | state | erd | class | sequence   # default architecture; sets which node shapes are allowed
direction: LR | TB        # default LR; TB for a flowchart or class diagram; not used by sequence
provider: aws | azure | gcp | generic   # default provider for nodes that omit it
theme: light | dark       # default light; or a mapping of a `base` and your own colours
profile: deployment-ownership             # opt-in blocking deployment checks
sources:
  - id: string               # unique authored reference id
    revision: 40-char hex    # declared Git object id
    path: relative POSIX path
    lines: [start, end]      # positive inclusive range
zones:
  - id: string
    label: string
    parent: string | null # nesting — omit for a top-level zone
    kind: generic | region | security # default generic
nodes:
  - id: string             # unique
    label: string
    sublabel: string       # optional secondary line
    shape: string          # flowchart: process | decision | terminal | data | subprocess
                           # state: state | start | end | choice
                           # class: class | interface | abstract | enum
                           # sequence: participant | actor
    fields: [{name, type, key, references}]   # erd only
    attributes: [string]   # class only; also `methods`
    service: string        # architecture only; icon cache slug — see services-aws.yaml / services-azure.yaml / services-gcp.yaml
    provider: string       # overrides the top-level provider for this node
    zone: string | null    # zone id this node belongs to
    color: "#RRGGBB"       # icon fill or outline color; always quote it
    owner: string          # required for non-external nodes under deployment-ownership
    external: boolean      # default false
    storage: boolean       # true requires a security zone under deployment-ownership
    highlight: boolean     # default false; at most two nodes per diagram
    sources: [source-id]     # optional declared source ids
edges:
  - id: string              # required and stable when using compare
    from: string            # node id
    to: string              # node id
    label: string           # required for security-boundary crossings under deployment-ownership
    type: realtime | batch | event | control | default
                             # class: association | inheritance | realization | aggregation | composition | dependency
                             # sequence: call | reply | async
    from_count: string       # erd (required) and class: 1, 0..1, 1..*, 0..*; also `to_count`
    sources: [source-id]     # optional declared source ids
  - block: alt | par         # sequence only; each section: {label, edges}
    sections: [...]
  - block: opt | loop        # sequence only
    label: string
    edges: [...]
```

### Deployment ownership validation

Set `profile: deployment-ownership` only when the spec is a deployment ownership record rather than a visual-only diagram. The profile fails closed: every node must resolve to exactly one `kind: region`, every non-external node needs a non-blank `owner`, every `storage: true` node must be inside `kind: security`, and a cross-security-zone edge needs a non-blank label naming its mechanism. It never infers those facts from labels, icons, service slugs, or layout. Omit `profile` to preserve existing behavior.

## Keep the drawing focused

- **Highlight the point, not the parts.** Set `highlight: true` on the one or two nodes the diagram is about, such as the changed service or the bottleneck. Leave it out when nothing stands out.
- **Split past about nine nodes.** One overview plus a diagram per area reads better than one dense drawing. Keep a larger diagram when the user asks for everything in one place.
- **Use `theme: dark`** for dark slides and pages, or set your own colours under `theme`. Do not recolour nodes one by one to build a theme.

## Connection type semantics

| type | color | style | use for |
|---|---|---|---|
| `realtime` | blue | solid | REST, gRPC, synchronous requests |
| `batch` | red | dashed | SFTP, file transfer, scheduled jobs |
| `event` | green | solid | pub-sub, webhooks, event-driven triggers |
| `control` | orange | solid | management plane, monitoring, config push |
| `default` | gray | solid | when semantics are unspecified or only one flow type exists |

A legend renders automatically whenever more than one connection type is used in a diagram; it's omitted entirely when every edge is `default`.

## Unsupported / partial coverage

- **Kubernetes and on-premises providers** have no dedicated icon set yet — model them with `provider: generic` (server, container, database, queue, and 31 other hand-drawn glyphs in `references/icons-generic.md`, 35 total) until a future milestone adds native K8s/on-prem icon coverage.
- **GCP and Azure icon coverage is narrower than AWS's** (297 and ~700 icons vs. 1037). `references/services-aws.yaml`, `references/services-azure.yaml`, and `references/services-gcp.yaml` each document that provider's specific gaps (e.g. GCP has no dedicated Vertex AI or Artifact Registry icon; Azure has no dedicated Pipelines/Boards/Artifacts icon) rather than silently substituting a misleading icon.
- **Interactive elements** (click-through, mode toggles) and animation are out of scope — this skill produces one static SVG. Use `static-web-artifacts-builder` or `animate`.
- **PNG/PDF export** for delivery isn't built in; `preview` makes a PNG to look at, limited to 2000px. Pipe the SVG through a converter afterward if a raster format is needed: `rsvg-convert diagram.svg -o diagram.png` or `cairosvg diagram.svg -o diagram.pdf`.

## Common patterns

### AWS serverless API

```yaml
title: Serverless API — us-east-1
provider: aws
direction: LR
zones:
  - id: vpc
    label: VPC 10.0.0.0/16
nodes:
  - id: cf
    label: CloudFront
    service: cloudfront
    color: "#8C4FFF"
  - id: apigw
    label: API Gateway
    service: api-gateway
    zone: vpc
    color: "#E7157B"
  - id: fn
    label: Lambda
    service: lambda
    zone: vpc
    color: "#ED7100"
  - id: ddb
    label: DynamoDB
    zone: vpc
    service: dynamodb
    color: "#C925D1"
edges:
  - {from: cf, to: apigw, label: HTTPS, type: realtime}
  - {from: apigw, to: fn, label: invoke, type: realtime}
  - {from: fn, to: ddb, label: query, type: realtime}
```

### Azure web app (top-to-bottom)

```yaml
title: Azure Web App
provider: azure
direction: TB
nodes:
  - {id: user, label: User, color: "#6B7280"}
  - {id: gw, label: App Gateway, service: application-gateways, color: "#0078D4"}
  - {id: app, label: App Service, service: app-services, color: "#0078D4"}
  - {id: db, label: SQL Database, service: sql-database, color: "#0078D4"}
edges:
  - {from: user, to: gw, label: HTTPS}
  - {from: gw, to: app}
  - {from: app, to: db, label: TDS}
```

### Multi-cloud pipeline

Mix providers freely — set `provider` per node instead of at the top level:

```yaml
title: Multi-Cloud Data Pipeline
direction: LR
nodes:
  - {id: ingest, label: Kinesis, provider: aws, service: kinesis, color: "#8C4FFF"}
  - {id: transform, label: Dataflow, provider: gcp, service: cloud-dataflow, color: "#4285F4"}
  - {id: notify, label: Logic Apps, provider: azure, service: logic-apps, color: "#0078D4"}
edges:
  - {from: ingest, to: transform, label: stream, type: event}
  - {from: transform, to: notify, label: alert, type: event}
```

### Flowchart

Boxes size themselves to their text. Every way out of a `decision` needs its own label:

```yaml
type: flowchart
title: Refund approval
nodes:
  - {id: start, label: Request received, shape: terminal}
  - {id: amount, label: "Amount over $500?", shape: decision}
  - {id: manager, label: Manager review}
  - {id: pay, label: Issue refund, shape: subprocess}
  - {id: closed, label: Closed, shape: terminal}
edges:
  - {from: start, to: amount}
  - {from: amount, to: manager, label: yes}
  - {from: amount, to: pay, label: no}
  - {from: manager, to: pay, label: approve}
  - {from: pay, to: closed}
```

### State diagram

`start`, `end` and `choice` are symbols without text; put events and conditions on the connections:

```yaml
type: state
title: Order lifecycle
nodes:
  - {id: begin, shape: start}
  - {id: draft, label: Draft}
  - {id: waiting, label: Awaiting payment}
  - {id: result, shape: choice}
  - {id: paid, label: Paid}
  - {id: finish, shape: end}
edges:
  - {from: begin, to: draft}
  - {from: draft, to: waiting, label: submit}
  - {from: waiting, to: result, label: payment result}
  - {from: result, to: waiting, label: retry}
  - {from: result, to: paid, label: ok}
  - {from: paid, to: finish}
```

### Entity-relationship diagram

Give every relationship both counts, and name the key a foreign key points at in `references`:

```yaml
type: erd
title: Orders schema
nodes:
  - id: customers
    fields:
      - {name: id, type: uuid, key: pk}
      - {name: email, type: text, key: uk}
  - id: orders
    fields:
      - {name: id, type: uuid, key: pk}
      - {name: customer_id, type: uuid, key: fk, references: customers.id}
      - {name: placed_at, type: timestamptz}
  - id: order_items
    fields:
      - {name: order_id, type: uuid, key: [pk, fk], references: orders.id}
      - {name: sku, type: text, key: pk}
      - {name: quantity, type: integer}
edges:
  - {from: customers, to: orders, label: places, from_count: 1, to_count: 0..*}
  - {from: orders, to: order_items, label: contains, from_count: 1, to_count: 1..*}
```

### Class diagram

Draw inheritance and realization from the child to its parent; the parent is placed on top. Quote attributes and methods:

```yaml
type: class
title: Payments
nodes:
  - {id: order, label: Order, attributes: ["-id: UUID"], methods: ["+total(): Money"]}
  - {id: line, label: OrderLine, attributes: ["+sku: String", "+quantity: int"]}
  - {id: method, label: PaymentMethod, shape: interface, methods: ["+charge(amount: Money): Receipt"]}
  - {id: card, label: CardPayment}
  - {id: bank, label: BankTransfer}
edges:
  - {from: order, to: line, type: composition, from_count: 1, to_count: 1..*}
  - {from: order, to: method, type: dependency, label: pays with}
  - {from: card, to: method, type: realization}
  - {from: bank, to: method, type: realization}
```

### Sequence diagram

List participants under `nodes` from left to right, and messages under `edges` in the order they happen. Answer a `call` with a `reply`; the participant is drawn as active in between. Use `async` when the sender does not wait:

```yaml
type: sequence
title: Checkout
nodes:
  - {id: customer, label: Customer, shape: actor}
  - {id: api, label: Order API}
  - {id: bank, label: Payment provider}
  - {id: mail, label: Email service}
edges:
  - {from: customer, to: api, label: Place order}
  - {from: api, to: api, label: Validate the basket}
  - {from: api, to: bank, label: Charge card}
  - {from: bank, to: api, label: result, type: reply}
  - block: alt
    sections:
      - label: payment accepted
        edges:
          - {from: api, to: mail, label: Send receipt, type: async}
          - {from: api, to: customer, label: Order confirmed, type: reply}
      - label: payment declined
        edges:
          - {from: api, to: customer, label: Ask for another card, type: reply}
```

### Vendor-neutral / on-prem

Omit `service` (or set `provider: generic`) for nodes with no cloud icon — they render as a colored placeholder with the label's first letter:

```yaml
title: On-Prem 3-Tier
provider: generic
direction: LR
nodes:
  - {id: lb, label: Nginx, color: "#3A3A3A"}
  - {id: app, label: App Servers, color: "#3A3A3A"}
  - {id: db, label: PostgreSQL, color: "#3A3A3A"}
edges:
  - {from: lb, to: app}
  - {from: app, to: db}
```

## Handling ambiguity

- Infer zone nesting from naming conventions (Region > VPC > Subnet, Resource Group > VNet > Subnet).
- Default to `default` connection type and no legend when the user doesn't specify flow semantics.
- Read a Mermaid `flowchart`, `stateDiagram`, `erDiagram`, `classDiagram` or `sequenceDiagram` the user supplies as the source of nodes and connections, and write the spec from it. There is no importer.
- Default to `LR` direction for request/data-flow diagrams, `TB` for hierarchical or layered ones.
- Use `provider: generic` and the hand-drawn icon set when no cloud provider is specified or the architecture is vendor-neutral.
- Ask for clarification only when the component list or topology is fundamentally unclear — never when a single icon is missing (fall back per Unsupported above).

## Exit codes and diagnostics

Every finding is a coded diagnostic carrying `code`, `severity`, `message`, `subject` (what it is about), `evidence` (the numbers that locate it), `supported_fixes` (spec-level moves), and sometimes `suppresses`. The exit code is the verdict:

| Exit | Meaning | Action |
|---|---|---|
| 0 | `validate` completed with no error findings, or `deliver` atomically committed a validated SVG bundle | Hand off the receipt and requested artifacts; any warnings are deliberate, explainable tradeoffs |
| 1 | A blocking finding or operational delivery failure | Apply a diagnostic's `supported_fixes`, or correct the output path or filesystem permissions |
| 2 | Usage error — missing subcommand, unreadable spec path, unknown flag or profile value, or a `preview` path that cannot be read or written | Correct the command |

`--json` prints the receipt and nothing else on stdout. It contains `input` and primary-SVG `artifact` SHA-256/byte records, `output.written`, `validation.checks_passed`/`checks_total`, quality, composition status, severity counts, and diagnostics. When `--emit drawio` is present, `artifacts` lists every committed output with its path, SHA-256, and byte count. `--quality showcase` raises `composition/*` route-geometry findings to errors; the default `standard` keeps them as warnings.

| Code | Meaning | Fix |
|---|---|---|
| `spec/*` | The spec is unanswerable: invalid YAML, no nodes, duplicate or missing ids, unknown zone/parent/edge endpoint, zone cycle, empty zone, a shape or field its `type` does not draw, or a malformed sequence block | Each diagnostic's `supported_fixes` names the field to change |
| `flow/unlabelled-branch`, `flow/duplicate-branch`, `flow/single-branch` | A `decision` or `choice` has a way out without a label, two with the same label, or fewer than two (blocking) | Label each connection with its condition, or use another shape |
| `flow/unreachable-node` | No connection leads to a node from a `start`, or from a `terminal` with a way out (blocking) | Add the missing connection, or give a second entry its own `start` or `terminal` |
| `relation/missing-count`, `relation/count-contradicts-key` | An erd relationship lacks a count, or allows many where a foreign key points at one (blocking) | Set `from_count` and `to_count`; model many-to-many through an entity that holds both keys |
| `relation/unknown-reference`, `relation/unlinked-reference` | A field's `references` names no existing field, or no relationship connects the two entities (blocking) | Correct the reference or add the relationship |
| `relation/wrong-parent-line`, `relation/count-on-parent`, `relation/inheritance-loop` | A class uses inheritance where realization belongs or the reverse, puts a count on either, or inherits from itself (blocking) | Follow the diagnostic's fix |
| `theme/low-contrast` | A `dark` or custom theme, or a node color on it, is too close to its background to read (blocking) | Move that color away from the background, or use a built-in theme |
| `theme/too-many-highlights` | More than two nodes are highlighted (warning) | Keep `highlight` on the nodes the diagram is about |
| `preview/no-converter`, `preview/failed` | No program here can turn the SVG into a PNG, or it failed | Install librsvg (`rsvg-convert`) or Chrome, or open the SVG directly |
| `usage/preview-path` | `preview` cannot read the SVG or write the PNG, or both are the same file | Correct the path |
| `sequence/reply-without-call` | A `reply` has no open `call` from the participant it goes to (blocking) | Add the call, or send the message as `call` or `async` |
| `sequence/unlabelled-section`, `sequence/duplicate-section` | A section of an `alt`, `opt` or `loop` has no condition, or two sections of an `alt` share one (blocking) | Set each section's `label` to its own condition |
| `flow/into-start`, `flow/out-of-end` | A connection enters a `start` or leaves an `end` (blocking) | Connect the neighbouring state instead |
| `icon/not-found` | The `service` slug is absent from that provider's cache, or the cache was never fetched | Use the exact slug from that provider's reference service map, or run `fetch_icons.py --provider <name>`; drop `service` to take the labeled placeholder deliberately |
| `engine/node-missing` | No `node` command on `PATH`, or it does not start | Install or reinstall Node.js |
| `engine/not-installed` | The pinned layout engine is missing or does not match its digest | Run `python3 -m engine.fetch_layout` |
| `engine/layout-failed` | The layout engine rejected the diagram or exceeded 60 seconds | Split the diagram into smaller ones |
| `layout/node-overlap`, `layout/zone-overlap`, `layout/foreign-node-in-zone` | Boxes collide, or a node lands inside a zone it does not belong to | Layout bug: the layout engine keeps these apart. Check that ids are unique, then report it |
| `layout/label-node-overlap` | A node covers an edge label, so the label cannot be read (blocking) | Shorten the edge label, or split the relationship through an intermediate node |
| `composition/label-collision` | An edge label has no clear position and is drawn over another label or a zone's border or title | Shorten the label, or merge parallel or opposite connections that say the same thing |
| `layout/label-overflow` | A `label` or `sublabel` cannot fit in its node box at the hard 6px minimum (blocking) | Shorten it, or move detail into `sublabel` |
| `editability/*` | The output contains raster, `<use>`, or an external reference | Renderer bug — a spec cannot cause this; report it |
| `usage/spec-unreadable` | The spec path does not exist or cannot be read | Pass an existing, readable YAML path |

A fetch failure (`could not fetch <provider> icons`) is a network problem, not a spec problem: rerun `fetch_icons.py` for that provider, which skips already-cached icons.

## Output

Report the SVG path, requested draw.io companion path, and any warning-severity findings left unresolved and why. Mention the icon-cache fetch cost only on the first render for a given provider.

## Reference table

| File | Contents | Read when |
|---|---|---|
| `references/spec-format.md` | Full YAML spec schema, field-by-field, with edge cases | Always, before authoring a spec |
| `references/services-aws.yaml` | AWS service name → icon slug + color, ~70 entries, documented gaps | Diagramming AWS components |
| `references/services-azure.yaml` | Azure service name → icon slug + color, ~45 entries, documented gaps | Diagramming Azure components |
| `references/services-gcp.yaml` | GCP service name → icon slug + color, ~35 entries, documented gaps | Diagramming GCP components |
| `references/icons-generic.md` | 35 hand-drawn generic icons (server, database, queue, user, …) for non-cloud diagrams | `provider: generic`, or any node with no cloud equivalent |
| `references/editability.md` | Why the output never uses `<use>`/raster/outlined text, and what "editable" actually verifies | Understanding or modifying the renderer's output contract |

## Engine

| File | Purpose |
|---|---|
| `engine/__main__.py` | `python3 -m engine` entry point for validate, deliver, preview, and compare. |
| `engine/pipeline.py` | Deterministic spec → SVG composition and render result. |
| `engine/commands.py` | Validation, delivery, comparison receipts, staging, and CLI dispatch. |
| `engine/elk.py`, `engine/elk_runner.js` | Spec → ELK graph → node, zone, and route geometry, through Node.js. |
| `engine/sequence.py` | Sequence diagram layout: gaps between lifelines, then message rows, activation bars and frames. No Node.js. |
| `engine/shapes.py` | Node sizes and outlines: how large each shape is and where a line meets it. |
| `engine/connectors.py` | Line endings: arrows, diamonds, triangles and crow's feet. |
| `engine/flow_checks.py`, `engine/relation_checks.py`, `engine/sequence_checks.py` | Logic checks for flowcharts and state diagrams, for erd and class diagrams, and for sequence diagrams. |
| `engine/theme.py`, `engine/theme_checks.py` | Every color the SVG and draw.io output use, and the contrast check. |
| `engine/preview.py` | SVG → PNG through `rsvg-convert` or a Chrome-based browser, for the look step. |
| `engine/fetch_layout.py` | Layout-engine installer; invoke with `python3 -m engine.fetch_layout`. |
| `engine/fetch_icons.py` | Local icon-cache builder; invoke with `python3 -m engine.fetch_icons`. |
| `engine/stencil2svg.py` | AWS/GCP stencil-to-SVG converter — internal. |
| `engine/svg_inline.py` | Azure real-SVG inliner/namespacer — internal. |
| `engine/data.py` | Single resolver for bundled assets and reference data. |

## Assets

| File | Contents |
|---|---|
| `assets/example-serverless.yaml` | A complete, real spec (AWS, zones, mixed connection types) — copy as a starting point |
| `assets/example-serverless.svg` | That spec's actual rendered output, committed for reference |
| `assets/generic-icons.json` | The data `BundledGenericIconLookup` reads; `references/icons-generic.md` is this same content in agent-readable form |
