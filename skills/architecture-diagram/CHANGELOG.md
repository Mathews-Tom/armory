# Changelog — Architecture Diagram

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
