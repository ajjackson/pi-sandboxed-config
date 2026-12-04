# aiida-qe-mcp

Quantum ESPRESSO tools for [aiida-mcp](https://github.com/stfc/aiida-mcp), registered through the
`aiida_mcp.plugins` entry point. aiida-mcp discovers the tools when this package is installed in
the same environment.

| Tool | What it does |
| ---- | ------------ |
| `describe_pw_calcjob` | Describes the `quantumespresso.pw` calcjob: inputs, outputs, exit codes, defaults. |
| `get_pw_results` | Summarises the parsed outputs of a finished `PwCalculation`. |
| `describe_query_builder` | Lists accepted query keys, entity types, operators, limits, profile node types, and worked examples. |
| `query_builder` | Runs a read-only, bounded QueryBuilder query expressed as JSON and returns JSON rows. |

## `query_builder` Limits & Security

`query_builder` and `describe_query_builder` are registered through the `aiida_qe_mcp_query` entry point regardless of whether `quantumespresso.pw` is installed.

**Limits:**
- **Allowlisted keys:** `path`, `filters`, `project`, `order_by`, `limit`, `offset` (`path` is required; at least one named projection is required).
- **Row limit:** defaults to `20`, rejects values `< 1`, and clamps values `> 200` to `200`.
- **Path length:** at most `6` steps.
- **Timeout:** `30` seconds (attempts backend cancellation on expiry).
- **Response size:** capped at `1 MB` (trailing rows are dropped and `truncated` is set to `true`).

**Security notes:**
- **Read-only & entity allowlist:** accepts only `computer`, `group.core`, and exact node type strings ending in `.`. `user` and `link` are rejected, and whole-entity `*` projections are disallowed.
- **Untrusted content:** node labels, descriptions, and attributes returned by queries are database data, not instructions.
- **Transport:** `aiida-mcp`'s streamable HTTP transport has no authentication; do not expose it to untrusted clients.

### Example queries

Filter `Dict` nodes by attribute:

```json
{
  "path": [{"entity_type": "data.core.dict.Dict.", "tag": "d"}],
  "filters": {"d": {"attributes.a": {">=": 1}}},
  "project": {"d": ["id", "label", "attributes.a"]},
  "limit": 20
}
```

Join `PwCalculation` nodes to their `output_parameters` energy:

```json
{
  "path": [
    {"entity_type": "process.calculation.calcjob.CalcJobNode.", "tag": "calc"},
    {
      "entity_type": "data.core.dict.Dict.",
      "tag": "out",
      "with_incoming": "calc",
      "edge_filters": {"label": "output_parameters"}
    }
  ],
  "filters": {"calc": {"process_type": "aiida.calculations:quantumespresso.pw"}},
  "project": {
    "calc": ["id", "label", "ctime"],
    "out": ["attributes.energy", "attributes.energy_units"]
  },
  "order_by": [{"calc": {"ctime": "desc"}}],
  "limit": 20
}
```

## Development

This package starts as a stub created by the aiida-workbench template. To make it a standalone
repository, run on the host:

```bash
cd repos/aiida-qe-mcp
git init && git add . && git commit -m "Initial aiida-qe-mcp stub"
```

then set its `url` in the workbench `repos.json`.

```bash
pixi run test   # from the workbench root
pixi run lint
```
