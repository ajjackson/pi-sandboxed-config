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
| `describe_qe_workflows` | Lists available QE workflows (`singlepoint`, `bands`), protocols, override structure, codes, and pseudo families. |
| `submit_pw_singlepoint` | Submits a protocol-based `PwBaseWorkChain` SCF calculation with validated overrides and dry-run support. |
| `submit_pw_bands` | Submits a protocol-based `PwBandsWorkChain` (SCF + k-path bands) with validated overrides and dry-run support. |
| `get_qe_workflow_results` | Summarises state, outcome, and results for a single-point or bands workflow. |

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

## QE Workflow Tools & Limits

`submit_pw_singlepoint`, `submit_pw_bands`, `describe_qe_workflows`, and `get_qe_workflow_results` are registered through the `aiida_qe_mcp_workflows` entry point when `quantumespresso.pw.base` and `quantumespresso.pw.bands` are installed.

**Inputs & limits:**
- **Structure:** pass exactly one of `structure_pk`, `structure_inline` (`cell`, `symbols`, `positions`, optional `pbc`), or `structure_text` + `structure_format` (`cif`, `xyz`, `extxyz`, `vasp`). Server filesystem paths are not accepted.
- **Protocols:** `fast`, `balanced` (default), `stringent`. Unrecognised override keys are rejected before any node is stored.
- **Electronic / spin:** `electronic_type` (`metal`, `insulator`), `spin_type` (`none`, `collinear`), `initial_magnetic_moments` (requires `spin_type="collinear"`).
- **Resources:** `num_machines` (>= 1), `num_mpiprocs_per_machine` (>= 1), optional `max_wallclock_seconds` (>= 1).
- **Dry run:** pass `dry_run=True` to validate inputs and inspect `effective_parameters` without storing nodes or submitting jobs.
- **Security:** submitting workflows executes `pw.x` on the host; do not expose `aiida-mcp`'s unauthenticated HTTP transport to untrusted clients.

### Workflow override examples

Single-point override (`submit_pw_singlepoint`):

```json
{
  "kpoints_distance": 0.5,
  "pw": {
    "parameters": {
      "SYSTEM": {
        "ecutwfc": 30
      }
    }
  }
}
```

Bands override (`submit_pw_bands`):

```json
{
  "scf": {
    "kpoints_distance": 0.3
  },
  "bands_kpoints_distance": 0.05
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
