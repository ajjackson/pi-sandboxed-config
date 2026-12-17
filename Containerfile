# Reference the official helper images as build stages
# This forces Podman to automatically resolve and pull them on fresh systems
FROM ghcr.io/astral-sh/uv:latest AS uv_source
FROM ghcr.io/prefix-dev/pixi:latest AS pixi_source

FROM node:24-bookworm-slim

# Copy uv from our pulled build stage
COPY --from=uv_source /uv /uvx /usr/local/bin/

# Copy pixi from our pulled build stage
COPY --from=pixi_source /usr/local/bin/pixi /usr/local/bin/pixi

# Install system dependencies (including ripgrep, fd, jq, emacs, patch, and build essentials)
RUN apt-get update && apt-get install -y --no-install-recommends \
    bash \
    fish \
    ca-certificates \
    git \
    ripgrep \
    fd-find \
    jq \
    make \
    curl \
    patch \
    emacs-nox \
    procps \
    graphviz \
    podman \
    crun \
    fuse-overlayfs \
    slirp4netns \
    uidmap \
    libcap2-bin \
 && ln -sf /usr/bin/fdfind /usr/local/bin/fd \
 && chmod u-s /usr/bin/newuidmap /usr/bin/newgidmap \
 && setcap cap_setuid=ep /usr/bin/newuidmap \
 && setcap cap_setgid=ep /usr/bin/newgidmap \
 && rm -rf /var/lib/apt/lists/*

# Delete pre-existing 'node' user with UID 1000 to avoid conflicts
RUN userdel -r node

# Create a non-root user 'pi' with standard UID 1000
# In a rootless outer container on Linux, the parent user namespace only contains UIDs up to 65536.
# Subordinate UIDs must stay within the parent namespace (1001-64535) so newuidmap can map them.
RUN useradd -u 1000 -m -s /bin/bash pi \
 && echo "pi:1001:64535" > /etc/subuid \
 && echo "pi:1001:64535" > /etc/subgid

# Pre-configure nested Podman engine, storage drivers, and default registries
RUN mkdir -p /etc/containers && \
    printf '[containers]\ncgroups = "disabled"\nnetns = "host"\nutsns = "host"\nipcns = "host"\ncgroupns = "host"\nlog_driver = "k8s-file"\n\n[engine]\ncgroup_manager = "cgroupfs"\nevents_logger = "file"\nruntime = "crun"\n' > /etc/containers/containers.conf && \
    printf '[storage]\ndriver = "overlay"\nrunroot = "/tmp/podman-run-1000/containers"\n\n[storage.options]\nmount_program = "/usr/bin/fuse-overlayfs"\nmountopt = "nodev,fsync=0"\n' > /etc/containers/storage.conf && \
    printf 'unqualified-search-registries = ["docker.io", "quay.io"]\n' > /etc/containers/registries.conf

# Set up global npm directory inside the pi user's home directory
# This allows the 'pi' user to install packages globally without root permissions
ENV NPM_CONFIG_PREFIX=/home/pi/.npm-global
ENV PATH=/home/pi/.npm-global/bin:$PATH
ENV NODE_PATH=/home/pi/.npm-global/lib/node_modules
ENV EDITOR="emacsclient -t"
ENV ALTERNATE_EDITOR=""
ENV XDG_RUNTIME_DIR=/tmp/podman-run-1000
ENV _CONTAINERS_USERNS_CONFIGURED=""

# Switch to non-root user 'pi'
USER pi
WORKDIR /home/pi

# Install pi-coding-agent and plugins globally in userspace (as user 'pi') during build time
RUN mkdir -p /home/pi/.npm-global/lib /home/pi/.pi/agent/pi-blackhole \
 && npm install -g @earendil-works/pi-coding-agent @twogiants/pi-anthropic-vertex @fission-ai/openspec@^2 pi-openspec-status pi-web-access pi-blackhole \
 && rm -rf /home/pi/.npm \
 && ARCH=$(uname -m | sed 's/x86_64/x64/;s/aarch64/arm64/') \
 && for d in $(find /home/pi/.npm-global/lib/node_modules -type d -name "@esbuild"); do \
      for target in "$d"/*; do \
        if [ -d "$target" ] && [ "$(basename "$target")" != "linux-${ARCH}" ]; then \
          rm -rf "$target"; \
        fi; \
      done; \
    done \
 && find /home/pi/.npm-global/lib/node_modules -name "*.map" -type f -delete \
 && find /home/pi/.npm-global/lib/node_modules -mindepth 3 -type d \( -name "test" -o -name "tests" -o -name "__tests__" -o -name "examples" \) -exec rm -rf {} + 2>/dev/null || true

# Pre-configure pi-blackhole with Gemini-based workers and manual compaction mode
RUN echo '{"compaction":"manual","compactionEngine":"blackhole","memory":true,"sessionFallback":true,"model":{"provider":"google-vertex","id":"gemini-3.8-flash","thinking":"low"},"observerModel":{"provider":"google-vertex","id":"gemini-3.5-flash-lite","thinking":"off"},"observerFallbackModels":[{"provider":"google-vertex","id":"gemini-3.8-flash","thinking":"off"},{"provider":"google-vertex","id":"gemini-3.7-flash","thinking":"off"},{"provider":"google-vertex","id":"gemini-2.5-flash-lite","thinking":"off"}],"reflectorModel":{"provider":"google-vertex","id":"gemini-3.8-flash","thinking":"low"},"reflectorFallbackModels":[{"provider":"google-vertex","id":"gemini-3.5-flash","thinking":"low"},{"provider":"google-vertex","id":"gemini-2.5-flash","thinking":"off"}],"dropperModel":{"provider":"google-vertex","id":"gemini-3.5-flash-lite","thinking":"off"},"dropperFallbackModels":[{"provider":"google-vertex","id":"gemini-3.8-flash","thinking":"off"},{"provider":"google-vertex","id":"gemini-3.7-flash","thinking":"off"},{"provider":"google-vertex","id":"gemini-2.5-flash-lite","thinking":"off"}]}' > /home/pi/.pi/agent/pi-blackhole/pi-blackhole-config.json

# Initialize OpenSpec global agent skills and prompts for pi inside ~/.pi/agent/
# OpenSpec 2.0+ installs skills into .agents/skills/
# TODO(openspec-v1-cleanup): Remove .pi/skills and .pi/prompts fallbacks once legacy v1 projects are retired
RUN TMP_DIR=$(mktemp -d) && \
    ( \
      cd "$TMP_DIR" && \
      openspec init --tools pi && \
      mkdir -p /home/pi/.pi/agent/skills /home/pi/.pi/agent/prompts && \
      if [ -d .agents/skills ]; then \
        cp -r .agents/skills/openspec-* /home/pi/.pi/agent/skills/; \
      elif [ -d .pi/skills ]; then \
        # Deprecated: OpenSpec v1 compatibility
        cp -r .pi/skills/openspec-* /home/pi/.pi/agent/skills/; \
      fi && \
      if [ -d .pi/prompts ]; then \
        # Deprecated: OpenSpec v1 compatibility
        cp -r .pi/prompts/opsx-*.md /home/pi/.pi/agent/prompts/ 2>/dev/null || true; \
      fi \
    ) && \
    rm -rf "$TMP_DIR"

# Copy build patches and custom agent extensions
COPY --chown=pi:pi patches/ /home/pi/.patches/
COPY --chown=pi:pi extensions/ /home/pi/.pi/agent/extensions/

# Install @lhl/pi-vertex globally and apply bugfix patches (fixes empty baseUrl in toPiModel, adds GLM-5.2 model).
RUN npm install -g @lhl/pi-vertex@1.1.9 && \
    patch -p1 -d /home/pi/.npm-global/lib/node_modules/@lhl/pi-vertex < /home/pi/.patches/pi-vertex-baseurl.patch && \
    patch -p1 -d /home/pi/.npm-global/lib/node_modules/@lhl/pi-vertex < /home/pi/.patches/pi-vertex-add-glm-5.2.patch && \
    rm -rf /home/pi/.patches /home/pi/.npm && \
    ARCH=$(uname -m | sed 's/x86_64/x64/;s/aarch64/arm64/') && \
    for d in $(find /home/pi/.npm-global/lib/node_modules -type d -path "*/koffi/build/koffi"); do \
      for target in "$d"/*; do \
        if [ -d "$target" ] && [ "$(basename "$target")" != "linux_${ARCH}" ]; then \
          rm -rf "$target"; \
        fi; \
      done; \
    done && \
    find /home/pi/.npm-global/lib/node_modules -name "*.map" -type f -delete && \
    find /home/pi/.npm-global/lib/node_modules -mindepth 3 -type d \( -name "test" -o -name "tests" -o -name "__tests__" -o -name "examples" \) -exec rm -rf {} + 2>/dev/null || true

# Install koaning/pi-marimo at a pinned commit with the container ports patch.
# The package has no runtime dependencies, so no npm install is needed here.
# marimo itself is not installed: the extension runs `uvx marimo@latest` on first use.
# `patch --fuzz=0` makes the build fail if the patch no longer applies to the pinned commit.
# The patch is copied here separately because the pi-vertex step above removes /home/pi/.patches.
COPY --chown=pi:pi patches/pi-marimo-container-ports.patch /home/pi/pi-marimo-container-ports.patch
RUN PI_MARIMO_SHA=7dcb9f65ae7841e00802fa0fce01c24c64b1b3e1 \
 && MARIMO_DIR=/home/pi/.pi/agent/extensions/pi-marimo \
 && git clone --quiet https://github.com/koaning/pi-marimo.git "$MARIMO_DIR" \
 && git -C "$MARIMO_DIR" -c advice.detachedHead=false checkout --quiet "$PI_MARIMO_SHA" \
 && patch -p1 --fuzz=0 -d "$MARIMO_DIR" < /home/pi/pi-marimo-container-ports.patch \
 && rm -rf "$MARIMO_DIR/.git" "$MARIMO_DIR/node_modules" /home/pi/pi-marimo-container-ports.patch

# Configure global settings with pre-installed packages and defaults
RUN echo '{"defaultProvider":"google-vertex","defaultModel":"gemini-3.8-flash","packages":["npm:pi-blackhole","npm:pi-openspec-status","npm:pi-web-access","npm:@twogiants/pi-anthropic-vertex","local:/home/pi/.pi/agent/extensions/pi-vertex-filter","local:/home/pi/.pi/agent/extensions/container-info","local:/home/pi/.pi/agent/extensions/openspec-autocomplete","local:/home/pi/.pi/agent/extensions/pi-marimo","local:/home/pi/.pi/agent/extensions/prompt-keybindings"]}' > /home/pi/.pi/agent/settings.json \
 && echo '{"app.thinking.toggle":["ctrl+shift+t","alt+shift+t"]}' > /home/pi/.pi/agent/keybindings.json

# Create fake api_key for benefit of extensions that don't know about GCP authentication:
# (pi recognises this sentinel and will fall back to appropriate system)
RUN echo '{"google-vertex":{"type":"api_key","key":"gcp-vertex-credentials"}}' > /home/pi/.pi/agent/auth.json \
 && chmod 600 /home/pi/.pi/agent/auth.json

# Pre-configure pi-web-access defaults (cheap model for fetch_content answer mode)
RUN echo '{"fetch":{"answerProvider":"google-vertex","answerModel":"gemini-3.5-flash-lite"}}' > /home/pi/.pi/agent/web-search.json

# Set workspace as the default working directory
# Note on Configuration Files Scoping:
# - Workspace configs (such as .pi/settings.json, session records, prompts, and skills) 
#   are automatically searched and loaded from the project folder (/workspace/.pi).
# - Built-in configuration files like 'models.json' or 'auth.json' are strictly scoped 
#   to the global agent directory (~/.pi/agent/models.json) and are not natively loaded 
#   from the workspace. The launcher script (pi-launch) automatically bind-mounts 
#   local files (e.g. .pi/models.json) to their expected home locations inside the sandbox.
WORKDIR /workspace

# Set entrypoint to run pi
ENTRYPOINT ["pi"]
