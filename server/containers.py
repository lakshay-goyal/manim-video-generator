"""Starts the containers of docker-compose.yml that stand in for hosted services."""

from __future__ import annotations

import subprocess
import time
from collections.abc import Callable

from tutor.config import ROOT
from tutor.llm import AgentError


def ensure(service: str, instead: str, answers: Callable[[], bool], seconds: float = 60) -> None:
    """Start the service unless it answers. `instead` names the setting that avoids Docker."""
    if answers():
        return
    start(service, instead)
    deadline = time.monotonic() + seconds
    while not answers():
        if time.monotonic() > deadline:
            raise AgentError(unreachable(service))
        time.sleep(0.5)


def unreachable(service: str) -> str:
    return (
        f"Could not reach the {service} container. Start Docker, then run: "
        f"docker compose up -d {service}"
    )


def start(service: str, instead: str) -> None:
    print(f"Starting the {service} container...", flush=True)
    command = ["docker", "compose", "-f", str(ROOT / "docker-compose.yml"), "up", "-d", service]
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=300)
    except FileNotFoundError:
        raise AgentError(
            f"Docker, which runs the {service} container, is not installed. "
            f"Install it or set {instead} in .env."
        ) from None
    except subprocess.TimeoutExpired:
        raise AgentError(unreachable(service)) from None
    if done.returncode:
        raise AgentError(f"{unreachable(service)}\n{done.stderr.strip()[-500:]}")
