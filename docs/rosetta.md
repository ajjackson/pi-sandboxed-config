# Apple Silicon and Rosetta

Use this guide to build and run amd64 containers on an Apple Silicon Mac.

## Set Up a New Podman Machine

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

Podman will now automatically configure the Apple Virtualization Framework with Rosetta directory sharing enabled.

## Build and Launch an amd64 Container

1. Build the amd64 container image:

   ```bash
   just build-amd64
   ```

2. Launch with the `-a` / `--amd64` flag:

   ```bash
   pi-launch -a
   # or in a specific directory:
   pi-launch -a -p ~/projects/my-x86-work
   ```

   The container is named `pi-{project_name}-amd64` to prevent naming collisions with native ARM containers running against the same workspace.

## Verify Rosetta

Check the Podman machine configuration:

```bash
podman machine inspect --format '{{.Rosetta}}'
```

Verify active kernel `binfmt` registration inside the VM:

```bash
podman machine ssh "test -f /proc/sys/fs/binfmt_misc/rosetta && echo 'Rosetta active' || echo 'Falling back to QEMU'"
```

## Enable Rosetta on an Existing Podman Machine

Whether you can enable Rosetta in place without image loss depends on your existing machine's provider.

### Existing `applehv` Machine

For a machine created with `applehv`, such as through an older Podman version or `--provider applehv`:

1. Add the following to `~/.config/containers/containers.conf`:

   ```toml
   [machine]
   provider = "applehv"
   rosetta = true
   memory = 8192
   cpus = 4
   ```

2. Restart the machine. `podman machine start` checks `containers.conf` on boot and configures the hypervisor:

   ```bash
   podman machine stop
   podman machine start
   ```

3. If inspection returns `true` but the kernel test still reports QEMU fallback, create the trigger file inside the VM and restart:

   ```bash
   podman machine ssh "sudo touch /etc/containers/enable-rosetta"
   podman machine stop && podman machine start
   ```

### Existing `libkrun` Machine

For a machine created with `libkrun` (the Podman 5.6+ / 6 default), Podman cannot change the VM's hypervisor provider in place. Recreate the machine; this deletes existing local images.

1. Add the `containers.conf` configuration shown above. Once set, no `--provider` CLI argument is needed during initialization.
2. Recreate the machine:

   ```bash
   podman machine stop
   podman machine rm
   podman machine init
   podman machine start
   ```
