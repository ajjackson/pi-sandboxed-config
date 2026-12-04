# aiida-qe-mcp

Quantum ESPRESSO tools for [aiida-mcp](https://github.com/stfc/aiida-mcp), registered through the
`aiida_mcp.plugins` entry point. aiida-mcp discovers the tools when this package is installed in
the same environment.

| Tool | What it does |
| ---- | ------------ |
| `describe_pw_calcjob` | Describes the `quantumespresso.pw` calcjob: inputs, outputs, exit codes, defaults. |
| `get_pw_results` | Summarises the parsed outputs of a finished `PwCalculation`. |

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
