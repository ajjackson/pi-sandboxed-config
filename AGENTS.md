# Agent Guidelines & Sandbox Operational Rules (AGENTS.md)

This file contains critical context about your runtime environment, persistence rules, and tool constraints. Read and follow these guidelines to ensure successful execution.

---

## PART 1: Operating in this Sandbox (FOR ALL SESSIONS)
*Every session running inside this container must adhere to these environmental rules, regardless of the target task.*

### 1. Storage & Persistence (`/workspace` vs. `/home/pi`)
* **`/workspace` (Persistent)**: This is a persistent volume mount mapped directly to the host's project directory. All files created, modified, or deleted here survive container restarts, session resumes, and host reboots.
* **`/home/pi` (Transient `tmpfs`)**: This directory is mounted as a transient in-memory filesystem (`--tmpfs /home/pi:U`). 
  * *Warning*: Any files or packages written to `/home/pi` (such as global npm packages via `npm install -g`, updates to `.bashrc`, `.profile`, or files under `/home/pi/.npm-global`) **are temporary and will be completely lost** when the container stops/exits.
  * *Extension Workaround*: If you need to install persistent extension dependencies, install them locally in the persistent workspace directory (e.g., run `run npm install` inside `/workspace/.pi/extensions/` to create a local `node_modules` directory).
  * *Python*: There is no system `python`, `python3`, or `pip` on `PATH`. **Always use the pre-installed `uv` or `pixi`**, which manage local, persistent environments inside `/workspace` (e.g., run `uv venv` or `pixi init`). Run all scripts, including one-off inline heredocs, with `uv run python ...` (or `uv run --with <pkg> python ...` for ad-hoc dependencies). If a bare `python3` command fails with "command not found", retry with `uv run python` instead of switching approach.

### 2. GCP / Google Vertex AI Environment & Auth
* **Pre-Authenticated**: You do not need to run `gcloud auth login` or set up Google Cloud SDK auth credentials. 
* **Credentials Path**: The environment variable `GOOGLE_APPLICATION_CREDENTIALS` is automatically set to `/secrets/gcp-credentials.json` (a read-only bind mount from the host).
* **Environment variables**: `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION`, and `CLOUD_ML_REGION` are automatically injected into the container environment. Use them directly.

### 3. Podman Namespace & Root Constraints
* **Non-Root User (`pi`)**: You run as the standard `pi` user (UID 1000) inside the container. 
* **No `sudo`**: You do not have `sudo` access, and standard root-access commands will fail.
* **Installing System Packages**: If you require system-level software (like `apt-get` packages), do not attempt to install them yourself. Instead, **ask the user** to run the following command in their host terminal:
  ```bash
  just root-install <container-name> <package-name>
  ```
* **Active Container Name**: The active container name typically follows the pattern `pi-{project-directory-name}` (e.g., `pi-sort-out-models`).
* **Nested Containers / Unit Tests**: Rootless Podman is installed inside the sandbox. When the sandbox is launched with `pi-launch -C` (or `--nested-containers`), `/dev/fuse` is mounted and `/proc` is unmasked, enabling nested container execution (e.g. `podman run --rm alpine uname -a` or containerized test suites). If `podman` fails with `/dev/fuse: No such file or directory` or `mount proc to proc: Operation not permitted`, instruct the user to relaunch the sandbox from the host with `pi-launch -C`. If `podman` fails with `newuidmap: write to uid_map failed: Operation not permitted`, verify subordinate UID mappings (`pi:1001:64535` in `Containerfile` or expanded host subuids).

### 4. Marimo Notebooks
* **Write the file first**: create the notebook `.py` file before calling `marimo_start`. The tool starts the server for an existing file.
* **Do not edit an open notebook**: once a notebook is open, change it through `marimo_execute` (code mode), not by editing the `.py` file.
* **Always give the full URL**: after `marimo_start` or `marimo_connect`, state the full URL from the tool result (including `access_token`) in your text reply. The user may not see tool output.

### 5. Git Worktree Isolation & Credentials
* **Read-Only Git Metadata**: `pi-launch` automatically resolves and volume-mounts Git metadata directories read-only (`:ro,z`). For standard repositories, `.git` is mounted read-only. For Git worktrees (created via `git worktree add --detach`), both the worktree git directory and common repository directory are mounted read-only at their host paths.
* **Inspect Commands Available**: Read-only Git commands (such as `git status`, `git diff`, `git log`, and inspecting `HEAD`) work inside the container without errors.
* **No Write Access or Credentials**: The container has **zero write permission** to Git history. Commands modifying Git state (such as `git commit`, `git add`, `git push`, `git checkout -b`) will fail with `Read-only file system`. No Git credentials, SSH keys, or write tokens are mounted into the container.
* **Commit & Push from Host**: Do not attempt to run Git write operations inside the container. Always instruct the user to review, commit, and push changes from their host terminal (outside the container).
* **Live TUI Footer Tracking**: The container TUI footer actively tracks `HEAD` via filesystem watchers. In detached worktrees, it renders the 8-character commit hash `(<hash>)`. In branch worktrees, it renders `(<branch>)`. When commits are made on the host, the footer updates live in real-time.

---

## PART 2: Developing / Modifying this Config (META-DEVELOPMENT)
*ATTENTION: Only follow this section if the user's specific prompt is to maintain, develop, or modify the `pi-sandboxed-config` project itself (e.g., updating the Containerfile, modifying the launcher script, or changing global settings).*

If you are developing or maintaining this configuration repository:

### 1. Rebuilding and Testing the Container Environment
If you make changes to the `Containerfile`, they will not be active until the container image is rebuilt on the host.
1. **Modify `Containerfile`**: Edit packages or configurations in `Containerfile`.
2. **Rebuild**: Instruct the user to run the build command in their host terminal:
   ```bash
   just build
   ```
3. **Test Local Run**: Run a fresh sandbox to verify the changes took effect.

### 2. Deploying the Launcher Script
When you make updates to the `pi-launch` python wrapper:
1. Instruct the user to redeploy the launcher to their local bin by running the install target on their host terminal:
   ```bash
   just install
   ```
2. The installer will copy `pi-launch` to `~/.local/bin/pi-launch` on their host.

### 3. Cleanups & Git Guidelines
1. **Keep the tree clean**: Verify that workspace-local files (like temporary `node_modules` or sessions) are properly ignored in `.gitignore`.
2. **Delegate git work**: Explain to the user what changes were made and instruct them to run Git commands (like `git add`, `git commit`, `git status`, or `git push`) from their host terminal outside the container.
