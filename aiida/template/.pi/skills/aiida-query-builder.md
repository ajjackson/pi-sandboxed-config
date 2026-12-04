---
name: aiida-query-builder
description: Build token-efficient, valid JSON queries for the aiida MCP query_builder tool without trial-and-error.
---
# AiiDA QueryBuilder MCP Tool

Use `mcp__aiida__describe_query_builder` once if you need the exact `node_type` strings in the current profile or the full operator/limit list.

## Common Entity Types & Provenance
- **Calculations**: `process.calculation.calcjob.CalcJobNode.` (filter QE `pw.x` with `"process_type": "aiida.calculations:quantumespresso.pw"`), or `process.calculation.CalculationNode.` for generic calculations.
- **Outputs**: join `data.core.dict.Dict.` with `"with_incoming": "<calc_tag>"` and `"edge_filters": {"label": "output_parameters"}`.
- **Structures**: `data.core.structure.StructureData.` (`"with_outgoing": "<calc_tag>"` for inputs).
- **Groups / Computers**: `group.core` (join nodes with `"with_group": "<grp_tag>"`), `computer`.

## Time Filters
`ctime` and `mtime` filters accept relative offsets directly—no clock check needed:
- `"-1h"`, `"-30m"`, `"-45s"`, `"-7d"`, `"-2w"` (offset before now)
- `"now"` or ISO 8601 strings (e.g. `"2026-12-04T16:00:00+00:00"`)
Example: `"filters": {"calc": {"ctime": {">=": "-1h"}}}`

## SQLite QueryBuilder Rules
- **`order_by` on `attributes.*` requires `cast`**: e.g. `{"out": {"attributes.energy": {"order": "asc", "cast": "f"}}}` (`f` float, `i` int, `t` text, `b` bool). Columns (`id`, `ctime`) take `"asc"` / `"desc"`.
- **Key existence**: use `{"attributes": {"has_key": "energy"}}`, not `{"attributes.energy": {"!==": null}}`.
- **Limits**: default 20, max 200, max 6 path steps, 30s timeout, 1 MB cap; `*` projections are rejected.
