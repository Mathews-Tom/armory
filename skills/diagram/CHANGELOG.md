# Changelog — Diagram

## 4.0.0

- BREAKING: the package is now `diagram`; it was `architecture-diagram`. There is no alias. Remove the old package after installing this one, or both compete for the same requests. Specs, commands and the icon and layout caches are unchanged.
- BREAKING: the `type` field of every JSON receipt is `diagram`; it was `architecture-diagram`.
- The skill now takes any request for a clean static diagram: architecture, flowchart, state, sequence, ER and class diagrams, and data flows, dependencies and org charts drawn as flowcharts. Hand-drawn and whiteboard diagrams stay with `tldraw`.
- It names what it does not draw: Gantt charts, timelines, mind maps and swimlanes.
- New guidance for dense graphs whose crossings cannot be avoided.
- draw.io companions name their page after the diagram's title instead of "Architecture Diagram".

## 3.4.0

- New `theme`: `light`, `dark`, or a base with your own colors, for every diagram type and its draw.io companion. Diagrams without `theme` look the same as before.
- New `highlight: true` on a node draws it in the accent color without moving anything.
- New `preview` command turns a delivered SVG into a PNG, and the workflow now has the agent look at it before handing the diagram over.
- New blocking `theme/low-contrast` finding for dark and custom themes, and a `theme/too-many-highlights` warning past two.
- A node `color` must be `#RGB` or `#RRGGBB`, as documented; anything else, such as `red`, reports `spec/invalid-color`. An unquoted `color: #8C4FFF`, which YAML reads as blank, used to drop the outline or icon tile.
- `compare` reports a changed `highlight`, and a `color` the spec leaves out as `null` instead of the default color.

## 3.3.0

- New `type: sequence`: participants and actors exchange `call`, `reply` and `async` messages down the page. A participant is drawn as active from a call to its reply.
- New `block` entries inside `edges` frame alternatives, parallel work, options and loops, and can be nested.
- New blocking `sequence/*` findings: a reply that answers no call, and a branch, option or loop without its own condition.
- Sequence diagrams need neither Node.js nor the layout engine.
- draw.io companions use its native lifelines, activation bars and frames.
- `compare` reports messages that moved up or down or changed block.
- A connection `type` of `call`, `reply` or `async` is refused in other diagrams instead of drawing a line without an arrow.
- Malformed entries in `nodes`, `zones` and `edges`, blank or non-text ids, a blank `direction` and control characters in text report a coded error or use the default. They previously ended in a traceback or an unreadable SVG.
- Fixed: a quote in an id broke the SVG.

## 3.2.0

- New `type: erd`: entities with typed fields and primary, foreign and unique keys, joined by relationships whose `from_count` and `to_count` are drawn as crow's feet.
- New `type: class`: classes, interfaces, abstract classes and enums with attributes and methods, joined by association, dependency, inheritance, realization, aggregation or composition. Parents are placed before their children, and counts are written at each end.
- New blocking `relation/*` findings: missing counts, references to missing fields or unconnected entities, counts that contradict a foreign key, the wrong line to a parent, and inheritance loops.
- draw.io companions use its native lists, crow's feet and UML line endings.
- Fixed: draw.io companions of architecture diagrams showed white icons on a white background, and zone titles ran over the first node. Icons now keep their colored tile and titles sit at the top.
- Fixed: the source badge of an unlabelled connection was drawn in the corner of the canvas instead of beside its line.
- A connection `type` that belongs to class diagrams, such as `inheritance`, is refused in other diagrams instead of drawing a line without an arrow.
- Fixed: edge labels in draw.io companions are placed where the SVG has them, instead of at the middle of the line.
- `compare` reports changed fields, attributes, methods and counts.

## 3.1.0

- New `type: flowchart` and `type: state`, with a `shape` per node: process, decision, terminal, data and subprocess, or state, start, end and choice. Omitting `type` still draws an architecture diagram.
- Flowchart and state boxes grow to fit their text instead of rejecting long labels.
- New blocking `flow/*` findings for these types: unlabelled, duplicate or missing branches, unreachable nodes, and connections into a start or out of an end.
- `compare` reports a changed `shape`.
- `label: yes`, `label: 404` and `id: 1` are read as text. They previously ended in a traceback.
- Chinese, Japanese and Korean text is measured at its full width and wraps between characters. An architecture label that overflowed its node is now shrunk, or rejected when it cannot fit.
- draw.io companions escape `<` and `&` in labels, so `a<b` is no longer read as markup, and left-to-right arrows reach the icon instead of stopping 6px short.
- Invalid YAML reports `spec/invalid-yaml`, and a refused date value still produces a JSON receipt. Both previously ended in a traceback.
- A loop inside a zone starts where the flow enters the zone. It could previously be drawn backwards.
- Straightening a line no longer moves it on top of a neighbouring line.
- A Node.js that does not start, or an unreadable layout-engine file, reports its coded error instead of a traceback.

## 3.0.0

- BREAKING: layout now needs Node.js and a one-time `python3 -m engine.fetch_layout`, which installs a pinned, digest-checked copy of the ELK layout engine into the user cache. Without either, commands exit 1 with `engine/node-missing` or `engine/not-installed`.
- BREAKING: every diagram is placed differently. Specs are unchanged and need no edits.
- Nodes outside a zone stay outside it, and sibling zones no longer overlap, whatever the order of `nodes`.
- Loops, self-connections, and parallel or opposite connections are routed around nodes instead of through them.
- Long edge labels get the room they need instead of blocking delivery.
- Lines no longer run through a node's own name in top-to-bottom diagrams.
- The canvas grows to fit a title wider than the diagram, and zone titles stay readable where a line crosses them.
- draw.io companions keep each line's own attachment points, so parallel lines stay separate.
- An empty or cyclic zone reports its coded error instead of ending in a traceback.

## 2.5.0

- Edge labels are placed beside their line and clear of icons, node text, other lines and zone borders. Labels on straight connections were previously hidden behind the target icon.
- The canvas grows to fit edge labels that extend past the outermost node.
- The legend draws `batch` as a dashed line, matching the diagram.
- A loop no longer pushes its nodes down the page. The loop starts at its first authored step.
- Generic icons keep their unfilled shapes instead of rendering solid black areas.
- New blocking findings: `layout/foreign-node-in-zone` when a node is drawn inside a zone it does not belong to, and `layout/label-node-overlap` when a node covers an edge label. Specs that hit these previously delivered a misleading diagram.
- `composition/label-collision` reports a label that has no clear position and lands on another label or a zone's border or title.
- Rows are spaced to leave room for zone headers, so a node above a zone no longer touches it.
- `composition/label-route-clearance` also reports a label struck through by its own line.
