# Serving Web Apps from the Sandbox

Servers started inside the sandbox are reachable from a browser on the host through published ports.

- **Defaults:** without `--port`, `pi-launch` publishes three host ports in the range `8800-8999`, each with the same number inside the container (for example `http://127.0.0.1:8942`, or `http://<public host>:8942` with `--public`). The choice is stable for a project path while those ports are free, and parallel sandboxes for different projects avoid ports already in use. The banner lists the URLs.
- **Explicit ports:** `pi-launch --port 8801 --port 9000-9002 --port 18801:8801` publishes exactly those ports. `HOST:CONTAINER` maps a host port to a different container port. An explicit host port that is already in use stops the launch with an error. Defaults are not added.
- **Loopback by default:** ports are published on `127.0.0.1` and not on other host interfaces unless you pass `--public` or an explicit address. Use `--no-ports` to publish nothing.
- **Public ports:** `pi-launch --public --port 8888` publishes only port 8888, on all host interfaces. `pi-launch --public` publishes the three default ports the same way. The banner lists one link per host for each public port. When you connect over SSH, the address you connected to comes first, then `127.0.0.1` (reachable through an SSH tunnel), then the host's other interface addresses. Pick the one your browser can reach. Some networks block parts of the default range (8800–8999); if a link times out from your laptop, relaunch with `--port <N>` for a port your network allows.
- **Mixed exposure:** `pi-launch --public --port 8801 --port 127.0.0.1:8802:8802 --port 10.0.0.5:8803:8803` publishes 8801 on all interfaces, 8802 on loopback only and 8803 on one address. Address prefixes apply to single ports, not to ranges.
- **Exposure warning:** the banner warns whenever a port is reachable from the network. Public ports rely on each server's own access control (for marimo, the access token in its URL).
- **Inside the container:** the launcher sets these variables so the agent and tools can discover the ports:
  - `PI_PORTS`: comma-separated container-side ports (for example `8942,8943,8944`).
  - `PI_PORT_MAP`: comma-separated `HOST:CONTAINER` pairs for mapped ports only (for example `18801:8801`). Not set when every host port equals its container port.
  - `PI_PORT_HOSTS`: comma-separated `CONTAINER:HOST` entries, one per link host, for ports not on `127.0.0.1` (for example `8801:vm.example.org,8801:127.0.0.1`). Not set when every port is on loopback.
  - `PI_VIS_BIND`: the address servers must bind to, `0.0.0.0`.
- **Bind convention:** a server inside the sandbox must listen on `0.0.0.0` (not `127.0.0.1`) so that Podman can forward traffic to it. Only the host side is restricted to loopback.
- **Remote sandboxes:** the preferred option keeps ports on loopback on the remote machine and forwards them over SSH from your laptop. Nothing is exposed to the network:

  ```bash
  ssh -L 8942:127.0.0.1:8942 -L 8943:127.0.0.1:8943 -L 8944:127.0.0.1:8944 user@remote-host
  ```

  Then open `http://127.0.0.1:8942` locally. Use the ports shown in the remote banner or `PI_PORTS`.
- **Access control:** any local user on the host can connect to a published loopback port. Anything that can reach a public port can connect to it. Tools that serve content must require their own token.
- **Public option on a remote VM:** `pi-launch --public` on the VM makes the ports reachable from your laptop without SSH forwarding. Check that the VM firewall or cloud security group allows the ports, and use `ss -ltn` on the VM to confirm the listener is on `0.0.0.0`.
