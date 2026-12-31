# Marimo Notebooks

The image includes [koaning/pi-marimo](https://github.com/koaning/pi-marimo) as a Pi package, so the agent can create a marimo notebook, run it, and work in it with you. You watch and interact in a browser on the host.

- **Pinned version:** the extension is cloned at commit `7dcb9f65ae7841e00802fa0fce01c24c64b1b3e1` (0.1.1) during the image build. The build fails if the patch does not apply to that commit.
- **Local patch:** `patches/pi-marimo-container-ports.patch` makes servers started by the extension bind to `PI_VIS_BIND`, run headless, use a port from `PI_PORTS` (one per running notebook), and report URLs using the host from `PI_PORT_HOSTS` (default `127.0.0.1`) and the host port from `PI_PORT_MAP`. It does not open a browser inside the sandbox. Without `PI_PORTS` the extension behaves as upstream.
- **marimo is not in the image:** the extension runs `uvx marimo@latest`. marimo is downloaded on the first marimo call in a container, not during the image build or container start-up. A session that never uses marimo downloads nothing. The download is lost when the container exits, so the first marimo call in each new container is slower.
- **Workflow:**
  1. The agent writes the notebook file (for example `analysis.py`).
  2. The agent calls `marimo_start`, which starts the server and prints a full URL such as `http://127.0.0.1:8942?access_token=...`.
  3. You open that URL in a browser on the host.
  4. The agent pairs with the open notebook and adds and runs cells, which you see update in the browser.

  Other tools: `marimo_list` (running notebooks), `marimo_connect` (pair with one by id), `marimo_execute` (run Python in the paired kernel), and the `/marimo` command (`/marimo <file.py>`, `open`, `list`, `disconnect`, `stop`).
- **Tokens:** each server gets a random access token. Pi stores it in a mode 0600 file under `/tmp/pi-marimo/tokens` and passes it to marimo with `--token-password-file`. The URL carries it as `access_token`; opening it sets a session cookie. A request without the token gets marimo's login page, not notebook content. The token is also in the server log under `/tmp/pi-marimo`, which is private to the container.
- **Limits:** the agent must not edit the notebook file while it is open in marimo; changes go through `marimo_execute`. If you do not open the URL before the extension's wait ends (about two minutes), `marimo_start` returns an error that includes the URL. The server keeps running, so open the URL and try again.
