#!/usr/bin/env python3
"""Create or complete an AiiDA workbench project on the host.

A new or empty project directory receives a copy of ``aiida/template`` plus the
sandbox system prompt and skills from this repository. For every entry in the
workbench ``repos.json``, a missing ``repos/<name>`` checkout is cloned from its
URL, or created from ``aiida/stubs/<stub>`` when no URL is set. Existing files
and checkouts are never overwritten, so the command is safe to repeat.

Runs on the host with the system Python (standard library only), because Git
clones need host credentials and write access to Git metadata.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

AIIDA_DIR = Path(__file__).resolve().parent
REPO_ROOT = AIIDA_DIR.parent
TEMPLATE_DIR = AIIDA_DIR / "template"
STUBS_DIR = AIIDA_DIR / "stubs"
MARKER_FILE = "repos.json"

# Sandbox guidance shared with other pi-launch projects, copied once at creation
SHARED_FILES = (
    ".pi/SYSTEM.md",
    ".pi/skills/python-code-style.md",
    ".pi/skills/python-uv-management.md",
    ".pi/skills/pytest-testing.md",
    ".pi/skills/ruff-linting-formatting.md",
)


def is_workbench(project_dir: Path) -> bool:
    """Return whether the directory already holds a workbench."""
    return (project_dir / MARKER_FILE).is_file() and (project_dir / "pixi.toml").is_file()


def create_workbench(project_dir: Path) -> None:
    """Copy the template and shared sandbox guidance into an empty directory."""
    shutil.copytree(TEMPLATE_DIR, project_dir, dirs_exist_ok=True)
    for relative in SHARED_FILES:
        target = project_dir / relative
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO_ROOT / relative, target)
    print(f"Created AiiDA workbench at {project_dir}")


def ensure_repo(project_dir: Path, entry: dict) -> None:
    """Clone or stub one development checkout under ``repos/`` if it is missing."""
    target = project_dir / "repos" / entry["name"]
    if target.exists():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    if entry.get("url"):
        print(f"Cloning {entry['url']} into repos/{entry['name']}")
        subprocess.run(["git", "clone", entry["url"], str(target)], check=True)
    elif entry.get("stub"):
        shutil.copytree(STUBS_DIR / entry["stub"], target)
        print(f"Created repos/{entry['name']} from stub (initialise it as a Git repository on the host)")
    else:
        print(f"Warning: repos.json entry '{entry['name']}' has neither url nor stub", file=sys.stderr)


def init_workbench(project_dir: Path) -> None:
    """Create the workbench if needed, then ensure its development checkouts."""
    project_dir = project_dir.resolve()
    project_dir.mkdir(parents=True, exist_ok=True)
    if not is_workbench(project_dir):
        if any(project_dir.iterdir()):
            raise SystemExit(
                f"Error: {project_dir} is not empty and is not an AiiDA workbench (no {MARKER_FILE} and pixi.toml)."
            )
        create_workbench(project_dir)
    entries = json.loads((project_dir / MARKER_FILE).read_text())["repos"]
    for entry in entries:
        ensure_repo(project_dir, entry)


def get_parser() -> argparse.ArgumentParser:
    """Build the command-line parser."""
    parser = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("project_dir", type=Path, help="Workbench project directory on the host")
    return parser


def main() -> None:
    """Initialise the workbench named on the command line."""
    init_workbench(get_parser().parse_args().project_dir)


if __name__ == "__main__":
    main()
