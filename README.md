# Pi Sandboxed Configuration

> **Project note**
>
> This is mostly written by LLM agents. Hopefully it will give me a sane environment to do agentic coding. I don't promise that it is reasonable. As my configuration evolves, hopefully the writing style will also improve. Please don't take things in this repo as representative of my usual writing or coding style...

A sandboxed, reproducible configuration for the [`pi-coding-agent`](https://github.com/earendil-works/pi-mono/tree/main/packages/coding-agent), designed for x86/ARM Linux VMs/VPS instances and Apple Silicon Macs.

## What You Get

- **Isolated workspaces:** Workspaces run in Podman containers as the non-root `pi` user; new empty directories are initialized as Git worktrees.
- **Persistent files and sessions:** Workspace changes and `.pi/sessions/` remain on the host across container restarts.
- **Host-controlled Git:** Git metadata is read-only inside the container, and no Git or SSH credentials are mounted. Review, commit, and push from the host.
- **Preinstalled tooling:** The image includes Pi extensions, `uv`, and `pixi`, with optional nested Podman support.

## Installation

### 1. Prerequisites

Install the following on your host system:

- [Podman](https://podman.io/)
- [Just](https://github.com/casey/just)
- Git
- Python 3

On Apple Silicon Macs, see the [Rosetta guide](docs/rosetta.md) before initializing Podman if you need to build or run amd64 images.

### 2. Install

Clone this repository, navigate to its directory, and run:

```bash
just build
just install
```

The installer copies `pi-launch` and `pi-status` to `~/.local/bin/` and creates these files when they do not already exist:

- `~/.config/pi-launcher/config.json`
- `~/.config/pi-launcher/.env`

Existing configuration files are not overwritten. Ensure that `~/.local/bin` is in your `PATH`.

### 3. Configure a Model Provider

#### Google Cloud Platform (Vertex AI)

Enable the Vertex AI API and save your service-account or user ADC credentials as a JSON file on the host. Set its path in `~/.config/pi-launcher/config.json`:

```json
{
  "repo_path": "/path/to/pi-sandboxed-config",
  "default_credentials_json": "/path/to/credentials.json"
}
```

`default_credentials_json` is the path to the JSON file, not its contents. During initial installation, you can set it by running `just install /path/to/credentials.json` instead of plain `just install`. Use `pi-launch -c /path/to/credentials.json` to override it for one launch.

Set the project and location in `~/.config/pi-launcher/.env`:

```bash
GOOGLE_CLOUD_PROJECT=my-gcp-project
GOOGLE_CLOUD_LOCATION=us-central1
```

The image also includes [`@twogiants/pi-anthropic-vertex`](https://github.com/twoGiants/pi-anthropic-vertex); no additional environment variable is required beyond the project and location above.

#### OpenRouter

Set your API key in the host environment or in `~/.config/pi-launcher/.env`:

```bash
OPENROUTER_API_KEY=sk-or-...
```

A value in the host environment takes precedence over the `.env` file. The default main model is `mistralai/mistral-5-flash`; Blackhole and web-search tasks use `mistralai/mistral-5-nano`. Override the main and shared worker models independently:

```bash
OPENROUTER_DEFAULT_MODEL=<provider>/<model>
OPENROUTER_WORKER_MODEL=<provider>/<model>
```

`OPENROUTER_WORKER_MODEL` applies to both Blackhole and web-search. Project-local Blackhole configuration takes precedence over the generated worker default.

#### Other Providers

Other Pi providers are untested and may require additional launcher configuration. Pi's `/login` does not configure models used independently by bundled extensions such as `pi-blackhole` and `pi-web-access`.

### 4. Configure tmux Status (Recommended)

`just install` also installs `pi-status`, which requires `fish`. Follow the [tmux setup guide](docs/tmux.md) to display Pi's working, done, error, blocked, and idle states in tmux tab names, including in nested or remote tmux sessions.

## Usage

To start a new sandboxed agent session, run `pi-launch` with the path to the writable workspace.

```bash
# Start in the current directory (defaults to current directory if -p is omitted)
pi-launch

# Or start in a specific folder path (creates a worktree if not already present)
pi-launch -p ~/projects/my-new-task
```

### Options

- `-p`, `--project-dir`: Workspace path. Defaults to the current working directory.
- `-a`, `--amd64`: Launch the amd64 image under Rosetta emulation on Apple Silicon. See the [Rosetta guide](docs/rosetta.md).
- `-r`, `--resume`: Resume a previous Pi session in this workspace.
- `-C`, `--nested-containers`, `--podman`: Enable nested rootless Podman for containerized tests.
- `-n`, `--name`: Custom container name. The default is `pi-{project_name}`, with a numeric suffix if that name already exists.
- `-i`, `--inspect`: Mount a read-only host directory under `/inspect/<basename>`; can be specified multiple times.
- `-c`, `--gcp-creds`: Override the Google Vertex credentials JSON path for this launch.
- `--port SPEC`: Publish a specific port, range, or mapping; can be specified multiple times. See [Serving Web Apps](docs/serving-web-apps.md) for the syntax and defaults.
- `--public`: Publish ports on all host interfaces instead of loopback. Cannot be combined with `--no-ports`.
- `--no-ports`: Publish no ports. Cannot be combined with `--port` or `--public`.

### What Happens Behind the Scenes

1. `pi-launch` checks whether the selected directory exists and creates it if necessary.
2. If the directory is empty, it runs `git worktree add --detach <path> HEAD` on the host to check out a clean copy of the config repo. Existing Git workspaces are reused; other nonempty directories are used with a warning.
3. It starts Podman with the workspace writable at `/workspace` and the active provider's credentials and configuration mounted read-only.
4. It passes `--approve` to Pi, trusting the workspace and loading the custom preambles, prompts, extensions, and skills from `.pi/`.
5. Additional arguments after `--` are forwarded directly to Pi, as in `pi-launch -- --offline`.

---

## Guides

- [Apple Silicon and Rosetta](docs/rosetta.md)
- [Serving Web Apps from the Sandbox](docs/serving-web-apps.md)
- [Marimo Notebooks](docs/marimo.md)
- [tmux Tab Status Indicators](docs/tmux.md)

## Advanced Workflows

### Spawning a Root Shell to Install Dependencies

By default, the agent runs as the non-root `pi` user and cannot install system packages. If it needs a system dependency, you can install it from another host terminal:

```bash
# Get a root terminal inside the running container (replace with your active container name)
just root pi-my-new-task

# Or directly install a package from the host:
just root-install pi-my-new-task python3-pip
```

### Running Containerized Tests (Nested Podman)
If your project test suite runs containers (e.g. testcontainers, isolated database fixtures, or Docker-based CI steps), launch the sandbox with `-C`:

```bash
pi-launch -C
# or: pi-launch -p ~/projects/my-task -C
```

Inside the sandbox, the agent can run rootless Podman commands directly:
```bash
podman run --rm alpine uname -a
```

### Merging Customizations Back into GitHub
If you ask the agent to help you design a new **skill** or **prompt template** inside a sandbox, it can write those files directly into `/workspace/.pi/skills/` or `/workspace/.pi/prompts/`.

When your workspace is a Git worktree, you can review and commit these files from your host terminal:
```bash
cd ~/projects/my-new-task

# Inspect changes
git status

# Create a branch for the changes
git checkout -b new-skill
git add .pi/skills/my-new-skill/
git commit -m "feat: add my new skill discovered during sandbox run"
```

### Cleaning Up Workspaces

To delete a workspace on the host when you are finished with it:

```bash
just clean-worktree ~/projects/my-new-task
```

This removes the directory, including uncommitted files, and prunes Git's internal references.

### Recovering a Closed or Killed Session

If your terminal is closed, your VPS reboots, or Podman is restarted, saved workspace files and Pi session histories remain on the host. Unsaved container-local state and running processes are lost when the container exits.

Session histories are stored in `/workspace/.pi/sessions/`, which maps back to the workspace on the host. Resume a saved conversation with `-r`:

```bash
# Resume the last session in the current directory workspace:
pi-launch -r

# Or resume inside a specific workspace directory:
pi-launch -p ~/projects/my-new-task -r
```

1. Pi displays an interactive list of previous sessions in that workspace.
2. Select the session you want to restore and press **Enter**.

