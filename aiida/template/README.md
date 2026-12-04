# AiiDA Workbench

A pixi project for running AiiDA with Quantum ESPRESSO and developing
[aiida-mcp](https://github.com/stfc/aiida-mcp) tools, created by `pi-launch --aiida` or
`just aiida-init` from pi-sandboxed-config.

## Layout

| Path | Contents |
| ---- | -------- |
| `pixi.toml`, `pixi.lock` | Environment (Python, QE, Open MPI, AiiDA) and tasks. |
| `scripts/workbench.py` | Profile, code and daemon management behind `pixi run setup/up/down`. |
| `repos.json` | Development checkouts to clone into `repos/` (edit URLs to use forks). |
| `repos/` | `aiida-mcp` and `aiida-qe-mcp`, installed in editable mode. Not tracked here. |
| `.aiida/` | AiiDA config, database, repository, broker queue, scratch. Not tracked. |
| `.pi/` | pi settings, MCP servers, workbench extension, system prompt and skills. |

## Usage

```bash
pixi run up        # first run installs the environment, profile, codes and pseudopotentials
pixi run status
pixi run verdi process list -a
pixi run down
```

Inside a pi-launch sandbox, the workbench extension runs `pixi run up` at startup.

## Backups

`.aiida/` holds all calculation data. Export portable snapshots with:

```bash
pixi run verdi archive create archives/$(date +%Y%m%d).aiida --all
```
