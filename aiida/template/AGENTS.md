# AiiDA Workbench: Agent Guidelines

This project is a workbench for orchestrating and analysing AiiDA workflows with Quantum ESPRESSO,
and for developing MCP tools for them. It runs inside the pi-launch Podman sandbox.

## Persistence

- `/workspace` (this project) persists across sessions. `/home/pi` and `/tmp` are lost when the
  session ends.
- Everything AiiDA stores lives under `.aiida/` (config, SQLite database, file repository, ZeroMQ
  broker queue, calculation scratch directories), because pixi sets `AIIDA_PATH` to the project root.
- The pixi environment lives in `.pixi/`. Python packages and executables come from `pixi.toml`;
  do not use `pip install`, `uv tool install` or global npm installs.

## Commands

Run everything through pixi so `AIIDA_PATH` and the environment are set:

| Command | Purpose |
| ------- | ------- |
| `pixi run up` | Create the profile, codes and pseudopotentials if missing; start the daemon. |
| `pixi run down` | Stop the daemon. |
| `pixi run status` | `verdi status`. |
| `pixi run verdi ...` | Any other `verdi` command. |
| `pixi run python script.py` | Run AiiDA Python scripts (call `aiida.load_profile()` first). |
| `pixi run test` / `pixi run lint` | Test and lint `repos/aiida-qe-mcp`. |
| `pixi run mcp-http` | Independent aiida-mcp server on port 8000 (streamable HTTP). |

The `.pi/extensions/aiida-workbench.ts` extension runs `pixi run up` when pi starts and
`pixi run down` on quit. `/aiida` shows the status. Run only one session per workbench at a
time: sessions share `.aiida/`.

## AiiDA setup

- Profile: `workbench` by default (`AIIDA_WORKBENCH_PROFILE` overrides it, set by
  `pi-launch --aiida <profile>`). SQLite storage, ZeroMQ broker; no PostgreSQL or RabbitMQ.
- Computer `localhost` (direct scheduler). Codes `pw@localhost`, `ph@localhost`, `pp@localhost`,
  `dos@localhost`, `projwfc@localhost` from the conda-forge `qe` package.
- Pseudopotentials: `SSSP/1.3/PBEsol/efficiency`, the default of the aiida-quantumespresso
  protocols (`get_builder_from_protocol`).
- Keep test calculations small (few atoms, `protocol="fast"`, at most a few MPI processes) so they
  finish within a session. Calculations running when the session ends are interrupted.

## MCP tools

- `.pi/mcp.json` starts the local aiida-mcp server (`aiida`) over stdio with `pixi run mcp`.
  Its tools are reached from `codemode` scripts as `mcp__aiida__<tool>`.
- Call `describe_query_builder` first to inspect accepted keys, entity types, operators, and
  profile node types before constructing `query_builder` queries.
- Call `describe_qe_workflows` first for protocols, codes, and override structure, and use
  `dry_run=True` on `submit_pw_singlepoint` / `submit_pw_bands` to verify effective parameters
  before submitting.
- `aiida-http` is a disabled entry for an independent server at `http://127.0.0.1:8000/mcp`.
  Enable it with `/mcp` after starting `pixi run mcp-http` in the background.
- The aiida-mcp HTTP transport has no authentication and binds `0.0.0.0:8000`. Only run it inside
  the sandbox or behind a localhost-only port mapping.

## Developing tools

- `repos/aiida-mcp` and `repos/aiida-qe-mcp` are separate Git repositories installed in editable
  mode. `repos.json` lists them; `just aiida-init` on the host clones missing ones.
- New QE tools go in `repos/aiida-qe-mcp/src/aiida_qe_mcp/mcp.py`, registered through the
  `aiida_mcp.plugins` entry point. Prefer tools that work through MCP alone, without shell access.
- After changing tool code, restart the server with `/mcp reconnect aiida` (or call the
  `rescan_plugins` tool after installing a new plugin package).
- Use `verdi` and Python scripts to create sample data while prototyping.

## Git

Git metadata of this project and of `repos/*` is mounted read-only and no credentials are
available. Ask the user to commit and push from the host.
