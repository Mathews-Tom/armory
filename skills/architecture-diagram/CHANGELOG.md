# Changelog — Architecture Diagram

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
