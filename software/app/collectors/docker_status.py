# SPDX-FileCopyrightText: 2026 Ernest Neijenhuis
# SPDX-License-Identifier: CC-BY-NC-4.0
"""Docker container status via the Docker Engine API.

Uses one list call per poll (`/containers/json?all=1`) and parses the short
status text, so it works through a read-only socket proxy that only allows
CONTAINERS and INFO/VERSION.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

IGNORE_LABEL = "oled-status.ignore"

_EXIT_RE = re.compile(r"Exited \((-?\d+)\)")


@dataclass
class Problem:
    name: str
    kind: str  # unhealthy | restarting | dead | exited(N)


@dataclass
class DockerStatus:
    ok: bool = False          # API reachable
    error: str | None = None
    version: str | None = None
    running: int = 0
    total: int = 0
    problems: list[Problem] = field(default_factory=list)


def classify(c: dict) -> str | None:
    """Return a problem kind for one container summary, or None if fine.

    `c` is an item of GET /containers/json (keys State, Status, ...).
    """
    state = (c.get("State") or "").lower()
    status = c.get("Status") or ""
    if state == "restarting":
        return "restarting"
    if state == "dead":
        return "dead"
    if state == "running" and "(unhealthy)" in status:
        return "unhealthy"
    if state == "exited":
        m = _EXIT_RE.search(status)
        if m and int(m.group(1)) != 0:
            return f"exited({m.group(1)})"
    return None


def summarize(containers: list[dict], ignore: set[str] = frozenset()) -> tuple[int, int, list[Problem]]:
    running = total = 0
    problems: list[Problem] = []
    for c in containers:
        names = [n.lstrip("/") for n in (c.get("Names") or [])]
        name = names[0] if names else (c.get("Id") or "?")[:12]
        labels = c.get("Labels") or {}
        if name in ignore or str(labels.get(IGNORE_LABEL, "")).lower() in ("1", "true", "yes"):
            continue
        total += 1
        if (c.get("State") or "").lower() == "running":
            running += 1
        kind = classify(c)
        if kind:
            problems.append(Problem(name, kind))
    order = {"unhealthy": 0, "restarting": 1, "dead": 2}
    problems.sort(key=lambda p: (order.get(p.kind, 3), p.name))
    return running, total, problems


class DockerCollector:
    def __init__(self, base_url: str | None = None, ignore: set[str] | None = None):
        self.base_url = base_url or os.environ.get("DOCKER_HOST", "unix:///var/run/docker.sock")
        env_ignore = {n.strip() for n in os.environ.get("DOCKER_IGNORE", "").split(",") if n.strip()}
        self.ignore = ignore if ignore is not None else env_ignore
        self._api = None
        self._version: str | None = None

    def _client(self):
        if self._api is None:
            import docker  # imported lazily so the rest runs without the SDK

            self._api = docker.APIClient(base_url=self.base_url, timeout=5)
        return self._api

    def collect(self) -> DockerStatus:
        try:
            api = self._client()
            if self._version is None:
                self._version = api.version().get("Version")
            running, total, problems = summarize(api.containers(all=True), self.ignore)
            return DockerStatus(True, None, self._version, running, total, problems)
        except Exception as e:  # noqa: BLE001 - any failure just shows "n/a"
            self._api = None
            self._version = None
            return DockerStatus(ok=False, error=type(e).__name__)


if __name__ == "__main__":
    print(DockerCollector().collect())
