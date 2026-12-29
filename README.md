# Pi Sandboxed Configuration

**This is mostly written by LLM agents. Hopefully it will give me a sane environment to do agentic coding. I don't promise that it is reasonable. As my configuration evolves, hopefully the writing style will also improve. Please don't take things in this repo as representative of my usual writing or coding style...**

A secure, sandboxed, and easily replicable configuration for the [`pi-coding-agent`](https://github.com/earendil-works/pi-mono/tree/main/packages/coding-agent). Designed to be kept in a public GitHub repository, this setup allows convenient, instant deployment on fresh x86/ARM Linux VMs/VPS instances as well as smooth sync-backs of custom extensions/skills to an ARM Mac laptop.

## Design Highlights

1. **Host-Workspace Isolation**: The agent runs inside a secure Podman container as a standard non-root user (`pi`), ensuring that it has no write-access to any directory outside the mounted workspace.
2. **Git Worktrees**: Each session checks out an isolated Git worktree of this configuration project at a workspace directory on the host. You can work with multiple workspaces simultaneously.
3. **No Private Keys Exposed**: The container does not have your Git or SSH keys. If the agent needs to check file diffs, it can do so locally inside the container, but you make commits and pushes safely from the host.
4. **Instant Key Refreshes**: Google Vertex credentials are bind-mounted read-only. When your credentials refresh on the host, the container sees the updated credentials in real-time.
5. **Persistent Workspace Sessions**: Sessions are written directly to `.pi/sessions/` within each workspace, ensuring your chat history persists across container restarts but is never leaked to your global home directory.
6. **Pre-installed Package Managers**: The environment includes `uv` and `pixi` pre-installed natively using multi-stage container builds. This empowers the agent to instantly create, solve, and test projects with their own complex Python/Conda dependencies.

---

## Directory Structure

This project uses the native `pi-coding-agent` structure which is automatically discovered when the workspace project is trusted:

```text
pi-sandboxed-config/
├── Containerfile         # Sandboxed environment builder
├── justfile              # Automation tasks (build, install, test, root commands)
├── dotenv.example        # Env configuration template (provider settings)
├── README.md
├── bin/
│   ├── pi-launch         # Python launcher CLI (argparse-based wrapper)
│   └── pi-status         # Host tmux helper (fish) aggregating pi pane titles per window
├── extensions/           # Built-in container extensions (container-info, etc.)
├── tests/                # Unit tests (run via `just test`)
└── .pi/                  # The native project configuration directory
    ├── settings.json     # Custom agent settings and model parameters
    ├── SYSTEM.md         # Custom preamble loaded on startup
    ├── prompts/          # Put your custom prompts (*.md) here
    ├── skills/           # Put your custom skills (directories or *.md) here
    └── extensions/       # Put your custom TypeScript/JS extensions here
```

### Why we use `.pi/` instead of `pi-config/` (Complexity Trade-off)
While dot-folders are hidden by default under normal shell commands (like `ls`), `pi-coding-agent` natively auto-discovers settings, prompts, skills, and extensions from a project's `.pi/` directory. 
By maintaining this standard directory layout, **zero manual configuration or mapping is required**, and the agent loads your preambles, custom prompt templates, skills, and TypeScript extensions natively out of the box.

---

## Installation

### 1. Prerequisites
Ensure you have the following installed on your host system:
* [Podman](https://podman.io/) (used for secure container execution)
* [Just](https://github.com/casey/just) (command runner)
* Python 3

#### Apple Silicon Mac Configuration (Recommended)
Starting in Podman 5.6+, Podman on macOS defaults to the `libkrun` provider and disables Rosetta (`rosetta = false`). If you plan to build or run `amd64` containers under near-native emulation using Rosetta, configure Podman **before** initializing your machine:

1. Ensure Rosetta 2 is installed on your Mac:
   ```bash
   softwareupdate --install-rosetta --agree-to-license
   ```
2. Create or edit `~/.config/containers/containers.conf`:
   ```toml
   [machine]
   provider = "applehv"
   rosetta = true
   memory = 8192      # In MiB (8 GB; default 2048 MB is insufficient for heavy builds/uv)
   cpus = 4           # Recommended: 4 vCPUs
   ```
3. Initialize and start the machine:
   ```bash
   podman machine init
   podman machine start
   ```
*(Note: Podman will now automatically configure the Apple Virtualization Framework with Rosetta directory sharing enabled).*

### 2. Setup Configuration
Clone this repository to your machine, navigate to the folder, and install:

```bash
# Build the sandboxed Podman container image
just build

# Install the pi-launch script to ~/.local/bin and generate configurations
# The GCP credentials path is optional; omit it to use OpenRouter with
# OPENROUTER_API_KEY from your host environment or ~/.config/pi-launcher/.env
# Replace /path/to/credentials.json with your actual GCP service account JSON key file
just install /path/to/credentials.json
```

The installer will:
1. Copy the python script `pi-launch` to `~/.local/bin/pi-launch`.
2. Generate global configuration settings inside `~/.config/pi-launcher/config.json`.
3. Create a `.env` variable template at `~/.config/pi-launcher/.env`.

Ensure that `~/.local/bin` is in your system `PATH`.

### 3. Configure Provider Settings
Open your global config env file:
```bash
nano ~/.config/pi-launcher/.env
```

Vertex mode activates automatically when the configured GCP credentials file is non-empty valid JSON with recognized credential fields (service account `private_key`/`client_email` or user ADC `refresh_token`/`client_id`) and `GOOGLE_CLOUD_PROJECT` is set to a real project ID (not the `your-gcp-project-id` placeholder):
```bash
GOOGLE_CLOUD_PROJECT=my-gcp-project
GOOGLE_CLOUD_LOCATION=us-central1
```

To use OpenRouter, provide `OPENROUTER_API_KEY` in the host environment or in `~/.config/pi-launcher/.env` (host environment takes precedence) and leave GCP credentials unset or invalid. The launcher starts in OpenRouter mode automatically, forwards the key, hides Vertex models, and uses OpenRouter defaults for Pi, `pi-blackhole`, and `web-search`:
```bash
OPENROUTER_API_KEY=sk-or-...
# Optional: override the default OpenRouter model slug
OPENROUTER_DEFAULT_MODEL=~google/gemini-helium-latest
```

When both valid Google Vertex credentials and `OPENROUTER_API_KEY` are present, Vertex mode is selected and `OPENROUTER_API_KEY` is still forwarded. Use `pi-launch -- --provider openrouter --model ...` for a one-off OpenRouter session on a Vertex-configured machine.

---

### Support for Anthropic Claude Models on Google Vertex AI

Our sandboxed environment includes pre-baked, first-class support for running Anthropic Claude models on Google Vertex AI via the popular [`@twogiants/pi-anthropic-vertex`](https://github.com/twoGiants/pi-anthropic-vertex) extension!

No complex TypeScript code copying or repository bloat is needed. The extension is installed globally when the container is built and loaded instantly on startup using a simple 2-line wrapper shim (`.pi/extensions/anthropic-vertex.ts`).

#### 1. Authenticate & Configure Google Vertex
Make sure your Google Vertex API is enabled and that you have configured your environment in `~/.config/pi-launcher/.env`:
```bash
GOOGLE_CLOUD_PROJECT=your-gcp-project-id
# Region where Claude models are enabled in your Vertex AI Model Garden (e.g., us-east5 or us-central1)
GOOGLE_CLOUD_LOCATION=us-central1
```

#### 2. Set Default Model and Provider
To make Anthropic Claude your default model, open `.pi/settings.json` and update the defaults:
```json
{
  "sessionDir": ".pi/sessions",
  "defaultProvider": "anthropic-vertex",
  "defaultModel": "claude-sonnet-4-6",
  "defaultThinkingLevel": "medium"
}
```

#### 3. Usage
You can run any Anthropic Claude models on Google Vertex AI. To check the list of available Vertex models:
```bash
pi-launch -- --list-models anthropic-vertex
```

Or start a session directly specifying the model:
```bash
pi-launch -- --provider anthropic-vertex --model claude-sonnet-4-6
```

---

## Usage

To start a new sandboxed agent session, run `pi-launch` with the path to the writeable workspace. 

```bash
# Start in the current directory (defaults to current directory if -p is omitted)
pi-launch

# Or start in a specific folder path (creates a worktree if not already present)
pi-launch -p ~/projects/my-new-task
```

### Options:
* `-p`, `--project-dir`: The path to the writeable workspace. Defaults to the current working directory.
* `-a`, `--amd64`: Launch using the amd64 container image (`pi-sandbox:amd64`) under Rosetta emulation on Apple Silicon.
* `-r`, `--resume`: Direct first-class flag to resume a previous Pi session inside this workspace.
* `-C`, `--nested-containers`, `--podman`: Enable nested rootless Podman inside the sandbox (mounts `/dev/fuse` and unmasks `/proc`) for running containerized unit tests.
* `-n`, `--name`: Custom container name. Defaults to `pi-{project_name}` (or `pi-{project_name}-amd64` when using `-a`), auto-incrementing (`-2`, `-3`) if already running.
* `-i`, `--inspect`: Path to a read-only directory on the host to mount under `/inspect/<basename>` inside the sandbox (can be specified multiple times).
* `-c`, `--gcp-creds`: Override path to Google Vertex credentials JSON. Required only for Vertex mode; without valid Vertex credentials the launcher starts in OpenRouter mode.
* `--port SPEC`: Publish a port. `SPEC` is `N` (single port), `N-M` (inclusive range), `HOST:CONTAINER` (mapping) or `ADDR:HOST:CONTAINER` (mapping on one IPv4 host address). Without an address the port uses `127.0.0.1`, or `0.0.0.0` with `--public`. Can be specified multiple times. When given, only these ports are published. See [Serving Web Apps from the Sandbox](#serving-web-apps-from-the-sandbox).
* `--public`: Publish ports without an explicit address on `0.0.0.0`, so they are reachable from the network. Ports given as `ADDR:HOST:CONTAINER` keep their address. Cannot be combined with `--no-ports`.
* `--no-ports`: Publish no ports and set no `PI_PORTS`, `PI_PORT_MAP`, `PI_PORT_HOSTS` or `PI_VIS_BIND` variables. Cannot be combined with `--port` or `--public`.

### What happens behind the scenes:
1. `pi-launch` checks if your selected directory exists. If not, it creates it.
2. If the directory is empty, it runs `git worktree add --detach <path> HEAD` on the host to check out a clean copy of your config repo.
3. It spawns the Podman sandbox, mounting the workspace to `/workspace`, then mounts the active provider's credentials and generated runtime configs read-only (Vertex credentials plus Vertex/OpenRouter defaults, or OpenRouter credentials/configs with Vertex models hidden).
4. It passes `--approve` to Pi, making it automatically trust the workspace and load the custom preambles, custom prompt commands, extensions, and skills from `.pi/`.
5. Any additional arguments you pass to `pi-launch` (such as `pi-launch -- --offline`) are forwarded directly to Pi.

---

## Advanced Workflows

### Running amd64 Containers on ARM Mac (Rosetta Emulation)
When working with software or binary dependencies only available for x86-64 / amd64 on Apple Silicon Macs, you can build and run an amd64 container using Podman and Rosetta:

1. **Build the amd64 container image**:
   ```bash
   just build-amd64
   ```
2. **Launch with the `-a` / `--amd64` flag**:
   ```bash
   pi-launch -a
   # or in a specific directory:
   pi-launch -a -p ~/projects/my-x86-work
   ```
   The container will automatically be named `pi-{project_name}-amd64` to prevent naming collisions with native ARM containers running against the same workspace.

3. **Verifying and Troubleshooting Rosetta**:
   Verify Rosetta is active on your Podman machine:
   ```bash
   # Check configuration (should return 'true')
   podman machine inspect --format '{{.Rosetta}}'

   # Verify active kernel binfmt registration inside the VM
   podman machine ssh "test -f /proc/sys/fs/binfmt_misc/rosetta && echo 'Rosetta active' || echo 'Falling back to QEMU'"
   ```

   **Enabling Rosetta on an Existing Podman Machine**:
   Whether you can enable Rosetta in-place without image loss depends on your existing machine's provider:

   * **Case A: Existing machine was created with `applehv`** (e.g. via older Podman or `--provider applehv`):
     You can enable Rosetta **in-place without losing images**. `podman machine start` dynamically checks `containers.conf` on boot and configures the hypervisor:
     1. Add to `~/.config/containers/containers.conf`:
        ```toml
        [machine]
        provider = "applehv"
        rosetta = true
        memory = 8192
        cpus = 4
        ```
     2. Restart the machine:
        ```bash
        podman machine stop
        podman machine start
        ```
     3. If `inspect` returns `true` but the kernel test still reports QEMU fallback, create the trigger file inside the VM and restart:
        ```bash
        podman machine ssh "sudo touch /etc/containers/enable-rosetta"
        podman machine stop && podman machine start
        ```

   * **Case B: Existing machine was created with `libkrun`** (Podman 5.6+ / 6 default):
     Podman cannot change an existing VM's hypervisor provider in-place. You must recreate the machine (note that this deletes any existing local images):
     1. Add the `containers.conf` file as shown above. (Once set in `containers.conf`, no `--provider` CLI argument is needed on init).
     2. Recreate the machine:
        ```bash
        podman machine stop
        podman machine rm
        podman machine init
        podman machine start
        ```

### Spawning a Root Shell to Install Dependencies
By default, the agent runs as the standard non-root `pi` user, which prevents it from writing to system files. 

If the agent needs a system dependency (like `curl` or a global npm package), **you** can install it on the fly from another host terminal window:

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

Since your workspace is a standard Git worktree, you can easily review and commit these files from your host terminal:
```bash
cd ~/projects/my-new-task

# Inspect changes
git status

# Create a branch or cherry-pick changes to your main configuration repository
git checkout -b new-skill
git add .pi/skills/my-new-skill/
git commit -m "feat: add my new skill discovered during sandbox run"
```

### Serving Web Apps from the Sandbox
Servers started inside the sandbox are reachable from a browser on the host through published ports.

* **Defaults:** without `--port`, `pi-launch` publishes three host ports in the range `8800-8999`, each with the same number inside the container (for example `http://127.0.0.1:8942`, or `http://<public host>:8942` with `--public`). The choice is stable for a project path while those ports are free, and parallel sandboxes for different projects avoid ports already in use. The banner lists the URLs.
* **Explicit ports:** `pi-launch --port 8801 --port 9000-9002 --port 18801:8801` publishes exactly those ports. `HOST:CONTAINER` maps a host port to a different container port. An explicit host port that is already in use stops the launch with an error. Defaults are not added.
* **Loopback by default:** ports are published on `127.0.0.1` and not on other host interfaces unless you pass `--public` or an explicit address. Use `--no-ports` to publish nothing.
* **Public ports:** `pi-launch --public --port 8888` publishes only port 8888, on all host interfaces. `pi-launch --public` publishes the three default ports the same way. The banner lists one link per host for each public port. When you connect over SSH, the address you connected to comes first, then `127.0.0.1` (reachable through an SSH tunnel), then the host's other interface addresses. Pick the one your browser can reach. Some networks block parts of the default range (8800–8999); if a link times out from your laptop, relaunch with `--port <N>` for a port your network allows.
* **Mixed exposure:** `pi-launch --public --port 8801 --port 127.0.0.1:8802:8802 --port 10.0.0.5:8803:8803` publishes 8801 on all interfaces, 8802 on loopback only and 8803 on one address. Address prefixes apply to single ports, not to ranges.
* **Exposure warning:** the banner warns whenever a port is reachable from the network. Public ports rely on each server's own access control (for marimo, the access token in its URL).
* **Inside the container:** the launcher sets these variables so the agent and tools can discover the ports:
  * `PI_PORTS`: comma-separated container-side ports (for example `8942,8943,8944`).
  * `PI_PORT_MAP`: comma-separated `HOST:CONTAINER` pairs for mapped ports only (for example `18801:8801`). Not set when every host port equals its container port.
  * `PI_PORT_HOSTS`: comma-separated `CONTAINER:HOST` entries, one per link host, for ports not on `127.0.0.1` (for example `8801:vm.example.org,8801:127.0.0.1`). Not set when every port is on loopback.
  * `PI_VIS_BIND`: the address servers must bind to, `0.0.0.0`.
* **Bind convention:** a server inside the sandbox must listen on `0.0.0.0` (not `127.0.0.1`) so that Podman can forward traffic to it. Only the host side is restricted to loopback.
* **Remote sandboxes:** the preferred option keeps ports on loopback on the remote machine and forwards them over SSH from your laptop. Nothing is exposed to the network:
  ```bash
  ssh -L 8942:127.0.0.1:8942 -L 8943:127.0.0.1:8943 -L 8944:127.0.0.1:8944 user@remote-host
  ```
  Then open `http://127.0.0.1:8942` locally. Use the ports shown in the remote banner or `PI_PORTS`.
* **Access control:** any local user on the host can connect to a published loopback port. Anything that can reach a public port can connect to it. Tools that serve content must require their own token.
* **Public option on a remote VM:** `pi-launch --public` on the VM makes the ports reachable from your laptop without SSH forwarding. Check that the VM firewall or cloud security group allows the ports, and use `ss -ltn` on the VM to confirm the listener is on `0.0.0.0`.

### Marimo Notebooks
The image includes [koaning/pi-marimo](https://github.com/koaning/pi-marimo) as a Pi package, so the agent can create a marimo notebook, run it, and work in it with you. You watch and interact in a browser on the host.

* **Pinned version:** the extension is cloned at commit `7dcb9f65ae7841e00802fa0fce01c24c64b1b3e1` (0.1.1) during the image build. The build fails if the patch does not apply to that commit.
* **Local patch:** `patches/pi-marimo-container-ports.patch` makes servers started by the extension bind to `PI_VIS_BIND`, run headless, use a port from `PI_PORTS` (one per running notebook), and report URLs using the host from `PI_PORT_HOSTS` (default `127.0.0.1`) and the host port from `PI_PORT_MAP`. It does not open a browser inside the sandbox. Without `PI_PORTS` the extension behaves as upstream.
* **marimo is not in the image:** the extension runs `uvx marimo@latest`. marimo is downloaded on the first marimo call in a container, not during the image build or container start-up. A session that never uses marimo downloads nothing. The download is lost when the container exits, so the first marimo call in each new container is slower.
* **Workflow:**
  1. The agent writes the notebook file (for example `analysis.py`).
  2. The agent calls `marimo_start`, which starts the server and prints a full URL such as `http://127.0.0.1:8942?access_token=...`.
  3. You open that URL in a browser on the host.
  4. The agent pairs with the open notebook and adds and runs cells, which you see update in the browser.
  Other tools: `marimo_list` (running notebooks), `marimo_connect` (pair with one by id), `marimo_execute` (run Python in the paired kernel), and the `/marimo` command (`/marimo <file.py>`, `open`, `list`, `disconnect`, `stop`).
* **Tokens:** each server gets a random access token. Pi stores it in a mode 0600 file under `/tmp/pi-marimo/tokens` and passes it to marimo with `--token-password-file`. The URL carries it as `access_token`; opening it sets a session cookie. A request without the token gets marimo's login page, not notebook content. The token is also in the server log under `/tmp/pi-marimo`, which is private to the container.
* **Limits:** the agent must not edit the notebook file while it is open in marimo; changes go through `marimo_execute`. If you do not open the URL before the extension's wait ends (about two minutes), `marimo_start` returns an error that includes the URL. The server keeps running, so open the URL and try again.

### Cleaning Up Workspaces
To delete a workspace on the host when you are finished with it:
```bash
just clean-worktree ~/projects/my-new-task
```
This safely deletes the directory and prunes Git's internal references.

### Recovering a Closed or Killed Session
If your terminal is closed, your VPS reboots, or Podman is restarted, **none of your progress is lost**.

Since your session histories are persisted inside `/workspace/.pi/sessions/` (which maps back to your workspace on the host), you can easily resume exactly where you left off using the first-class `-r` parameter:

```bash
# Resume the last session in the current directory workspace:
pi-launch -r

# Or resume inside a specific workspace directory:
pi-launch -p ~/projects/my-new-task -r
```

1. Pi will display an interactive terminal list of your previous sessions in that workspace.
2. Select the session you want to restore and hit **Enter** to resume!

### tmux Tab Status Indicators

The `container-info` extension publishes agent lifecycle state into the terminal title via `OSC 0` without modifying `tmux` session or tab names:

- `⚡` — working (agent running a turn)
- `✓` — done (completed cleanly, waiting for your next input)
- `×` — error (last assistant turn ended with an error)
- `?` — blocked (extension/tool dialog waiting for input)
- `π` — idle (session open, no unread result)

When multiple `pi` panes share one `tmux` tab, their badges are joined with `|` in pane order (for example `⚡|π`).

#### 1. Host `tmux.conf` Integration

Running `just install` installs `pi-status` (requires `fish`) to `~/.local/bin/pi-status`. Add the following block to your host `~/.config/tmux/tmux.conf` (or `~/.tmux.conf`). The `-x` guard makes it a silent no-op on machines where `pi-status` is not installed, so it is safe to share in a general dotfiles repo:

```tmux
# Example tab styles (adjust fg=brightwhite / fg=blue below to match your theme)
set -g window-status-style bg=blue,fg=brightwhite
set -g window-status-current-style bg=brightwhite,fg=blue

set -g window-status-format "#I:#{?@pi_status_inactive,#{@pi_status_inactive} ,}#W#{?window_flags,#{window_flags}, }"
set -g window-status-current-format "#I:#{?@pi_status_active,#{@pi_status_active} ,}#W#{?window_flags,#{window_flags}, }"

# Aggregate containerized pi pane statuses per window into @pi_status (requires tmux 3.2+)
set-hook -g pane-title-changed 'run-shell -b "if [ -x \"\$HOME/.local/bin/pi-status\" ]; then \"\$HOME/.local/bin/pi-status\" #{?hook_window,#{hook_window},#{window_id}}; fi"'
set-hook -g after-kill-pane 'run-shell -b "if [ -x \"\$HOME/.local/bin/pi-status\" ]; then \"\$HOME/.local/bin/pi-status\" #{?hook_window,#{hook_window},#{window_id}}; fi"'
set-hook -g pane-died 'run-shell -b "if [ -x \"\$HOME/.local/bin/pi-status\" ]; then \"\$HOME/.local/bin/pi-status\" #{?hook_window,#{hook_window},#{window_id}}; fi"'
set-hook -g pane-exited 'run-shell -b "if [ -x \"\$HOME/.local/bin/pi-status\" ]; then \"\$HOME/.local/bin/pi-status\" #{?hook_window,#{hook_window},#{window_id}}; fi"'
```

#### 2. Nested / Remote `tmux` Requirements

If you run `pi-launch` inside a nested remote `tmux` session (for example, over SSH for session persistence), the inner `tmux` server must forward `#{pane_title}` to the outer SSH PTY:

- **As `tmux.conf` lines** (on the remote host):
  ```tmux
  set -g set-titles on
  set -g set-titles-string "#{pane_title}"
  set -as terminal-features ',*:title'

  # Optional: keep the remote tmux session visually invisible
  set -g status off
  set -g pane-border-status off
  ```

- **As `tmux` CLI `set` flags** (for headless wrapper scripts):
  ```bash
  tmux new-session -A -s "$session" \; \
    set -g status off \; \
    set -g pane-border-status off \; \
    set -g set-titles on \; \
    set -g set-titles-string "#{pane_title}" \; \
    set -as terminal-features ',*:title'
  ```

