"""Set up and start the AiiDA profile of this workbench.

Run through pixi so that ``AIIDA_PATH`` points at the project directory::

    pixi run setup   # profile, codes and pseudopotentials (idempotent)
    pixi run up      # setup, clear stale daemon state, start the daemon
    pixi run down    # stop the daemon

The profile name is taken from ``AIIDA_WORKBENCH_PROFILE`` (set by
``pi-launch --aiida <profile>``), then the current default profile, then
``workbench``.
"""

from __future__ import annotations

import argparse
import os
import shutil
import socket
import subprocess
from pathlib import Path

from aiida import load_profile, orm
from aiida.common.exceptions import NotExistent
from aiida.engine.daemon.client import DaemonClient
from aiida.manage.configuration import get_config, reset_config

DEFAULT_PROFILE = "workbench"
PROFILE_ENV_VAR = "AIIDA_WORKBENCH_PROFILE"
COMPUTER_LABEL = "localhost"
COMPUTER_PREPEND_TEXT = "export OMP_NUM_THREADS=1"
DAEMON_WORKERS = 2
# Default family of the aiida-quantumespresso protocols (get_builder_from_protocol)
PSEUDO_FAMILY = "SSSP/1.3/PBEsol/efficiency"
PSEUDO_INSTALL_ARGS = ["sssp", "--version", "1.3", "--functional", "PBEsol", "--protocol", "efficiency"]

# Code label -> (executable, default calcjob entry point)
QE_CODES = {
    "pw": ("pw.x", "quantumespresso.pw"),
    "ph": ("ph.x", "quantumespresso.ph"),
    "pp": ("pp.x", "quantumespresso.pp"),
    "dos": ("dos.x", "quantumespresso.dos"),
    "projwfc": ("projwfc.x", "quantumespresso.projwfc"),
}


def resolve_profile_name() -> str:
    """Return the profile requested by the environment, the default profile, or the fallback."""
    if requested := os.environ.get(PROFILE_ENV_VAR):
        return requested
    return get_config(create=True).default_profile_name or DEFAULT_PROFILE


def ensure_profile(profile_name: str) -> None:
    """Create the profile with ``verdi presto`` if missing and make it the default."""
    config = get_config(create=True)
    if profile_name not in config.profile_names:
        print(f"Creating profile '{profile_name}' (SQLite storage, ZeroMQ broker)")
        subprocess.run(
            ["verdi", "presto", "--profile-name", profile_name, "--use-zeromq"],
            check=True,
        )
        reset_config()
        config = get_config(create=True)
    if config.default_profile_name != profile_name:
        config.set_default_profile(profile_name, overwrite=True).store()
        print(f"Default profile set to '{profile_name}'")


def ensure_computer(computer: orm.Computer) -> None:
    """Point the computer at the MPI launcher and thread settings of the pixi environment.

    Job scripts run in a login shell, which does not inherit the pixi environment,
    so ``mpirun`` needs an absolute path and environment settings go in the prepend text.
    """
    mpirun = shutil.which("mpirun")
    if mpirun is None:
        print("Warning: mpirun not found on PATH; leaving the computer MPI command unchanged")
        return
    mpirun_command = [mpirun, "-np", "{tot_num_mpiprocs}"]
    if computer.get_mpirun_command() != mpirun_command:
        computer.set_mpirun_command(mpirun_command)
        print(f"Set MPI command of '{computer.label}' to {' '.join(mpirun_command)}")
    if computer.get_prepend_text() != COMPUTER_PREPEND_TEXT:
        computer.set_prepend_text(COMPUTER_PREPEND_TEXT)
        print(f"Set prepend text of '{computer.label}'")


def ensure_codes(computer: orm.Computer) -> None:
    """Register the Quantum ESPRESSO executables of the pixi environment as codes."""
    for label, (executable, entry_point) in QE_CODES.items():
        filepath = shutil.which(executable)
        if filepath is None:
            print(f"Skipping code '{label}': {executable} not found on PATH")
            continue
        try:
            code = orm.load_code(f"{label}@{computer.label}")
        except NotExistent:
            orm.InstalledCode(
                label=label,
                computer=computer,
                filepath_executable=filepath,
                default_calc_job_plugin=entry_point,
            ).store()
            print(f"Registered code '{label}@{computer.label}' -> {filepath}")
            continue
        if str(code.filepath_executable) != filepath:
            print(f"Warning: code '{code.full_label}' points at {code.filepath_executable}, expected {filepath}")


def ensure_pseudos() -> None:
    """Install the SSSP pseudopotential family if it is not present."""
    if orm.QueryBuilder().append(orm.Group, filters={"label": PSEUDO_FAMILY}).count():
        return
    print(f"Installing pseudopotential family {PSEUDO_FAMILY}")
    subprocess.run(["aiida-pseudo", "install", *PSEUDO_INSTALL_ARGS], check=True)


def setup(profile_name: str) -> None:
    """Create or complete the profile, codes and pseudopotentials."""
    ensure_profile(profile_name)
    load_profile(profile_name, allow_switch=True)
    computer = orm.load_computer(COMPUTER_LABEL)
    ensure_computer(computer)
    ensure_codes(computer)
    ensure_pseudos()


def _is_live_daemon_process(pid_file: Path, profile_name: str) -> bool:
    """Return whether the PID file names a ``verdi -p <profile> daemon ...`` process here."""
    try:
        # The circus file holds "<pid>", the broker file "aiida-zeromq-broker <pid>"
        pid = int(pid_file.read_text().split()[-1])
        args = Path(f"/proc/{pid}/cmdline").read_bytes().decode(errors="replace").split("\0")
    except (OSError, ValueError, IndexError):
        return False
    profile_args = ["-p", profile_name, "daemon"]
    return any(arg.endswith("verdi") and args[i + 1 : i + 4] == profile_args for i, arg in enumerate(args))


def clear_stale_state(client: DaemonClient, profile_name: str) -> None:
    """Remove daemon and broker PID files left behind by a previous container.

    Each sandbox session runs in a new container, so a PID recorded by an earlier
    session may now belong to an unrelated process. Files are removed only when
    the recorded process is not a daemon or broker process in this container.
    """
    broker_dir = Path(client._zmq_broker_service_dir)
    stale_groups = [
        (Path(client.circus_pid_file), [Path(client.circus_socket_file), Path(client.circus_port_file)]),
        (broker_dir / "broker.pid", [broker_dir / "broker.sockets", broker_dir / "broker.status"]),
    ]
    for pid_file, companions in stale_groups:
        if not pid_file.exists() or _is_live_daemon_process(pid_file, profile_name):
            continue
        for path in (pid_file, *companions):
            path.unlink(missing_ok=True)
        print(f"Removed stale state: {pid_file}")


def record_host(client: DaemonClient) -> None:
    """Record the container that owns the daemon and warn if another one did before."""
    host_file = Path(client.circus_pid_file).with_name("workbench-host")
    current = socket.gethostname()
    if host_file.exists() and (previous := host_file.read_text().strip()) != current:
        print(f"Note: daemon was last started in '{previous}'. Run one session per workbench at a time.")
    host_file.write_text(f"{current}\n")


def up(profile_name: str) -> None:
    """Run setup, clear stale daemon state and start the daemon."""
    setup(profile_name)
    client = DaemonClient(get_config().get_profile(profile_name))
    # is_daemon_running only checks that the PID file exists, so clear stale files first
    clear_stale_state(client, profile_name)
    if client.is_daemon_running:
        print(f"Daemon already running for profile '{profile_name}'")
        return
    record_host(client)
    # Start through verdi so the daemon records the same Python binary as later verdi calls
    subprocess.run(["verdi", "-p", profile_name, "daemon", "start", str(DAEMON_WORKERS)], check=True)
    print(f"Daemon started for profile '{profile_name}' with {DAEMON_WORKERS} workers")


def down(profile_name: str) -> None:
    """Stop the daemon if it is running."""
    client = DaemonClient(get_config().get_profile(profile_name))
    if not client.is_daemon_running:
        print(f"Daemon not running for profile '{profile_name}'")
        return
    client.stop_daemon(wait=True)
    print(f"Daemon stopped for profile '{profile_name}'")


COMMANDS = {"setup": setup, "up": up, "down": down}


def get_parser() -> argparse.ArgumentParser:
    """Build the command-line parser."""
    parser = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("command", choices=sorted(COMMANDS))
    parser.add_argument(
        "--profile",
        help=f"AiiDA profile name (default: ${PROFILE_ENV_VAR}, the default profile, or '{DEFAULT_PROFILE}')",
    )
    return parser


def main() -> None:
    """Dispatch the requested command."""
    args = get_parser().parse_args()
    COMMANDS[args.command](args.profile or resolve_profile_name())


if __name__ == "__main__":
    main()
