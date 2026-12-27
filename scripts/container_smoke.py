"""Local Docker Compose smoke validation for the private repository."""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Mapping, Sequence

PROJECT = "modacct-local-smoke"
COMPOSE_FILE = "config/docker-compose.yml"
COMPOSE = ("docker", "compose", "-p", PROJECT, "-f", COMPOSE_FILE)
HEALTH_ENDPOINTS = (
    ("api", "http://127.0.0.1:8000/health"),
    ("web", "http://127.0.0.1:8501/_stcore/health"),
)


def _run(
    command: Sequence[str],
    *,
    env: Mapping[str, str] | None = None,
    check: bool = True,
    capture_output: bool = False,
) -> subprocess.CompletedProcess[str]:
    print("+", " ".join(command))
    return subprocess.run(
        tuple(command),
        env=dict(env) if env is not None else None,
        check=check,
        capture_output=capture_output,
        text=True,
        encoding="utf-8",
    )


def _capture(command: Sequence[str], *, env: Mapping[str, str]) -> str:
    return _run(command, env=env, capture_output=True).stdout.strip()


def _verify_missing_secret_is_rejected(base_env: Mapping[str, str]) -> None:
    env = dict(base_env)
    env.pop("MODACCT_JWT_SECRET_KEY", None)
    result = _run((*COMPOSE, "config"), env=env, check=False, capture_output=True)
    output = (result.stdout or "") + (result.stderr or "")
    if result.returncode == 0:
        raise RuntimeError("Compose unexpectedly accepted a missing MODACCT_JWT_SECRET_KEY")
    if "MODACCT_JWT_SECRET_KEY" not in output:
        raise RuntimeError("Compose failed for an unexpected reason while checking the missing JWT secret")


def _show_diagnostics(env: Mapping[str, str], service: str) -> None:
    _run((*COMPOSE, "ps"), env=env, check=False)
    _run((*COMPOSE, "logs", service), env=env, check=False)


def _wait_for_health(env: Mapping[str, str], service: str, url: str) -> None:
    for _attempt in range(60):
        try:
            with urllib.request.urlopen(url, timeout=3.0) as response:  # noqa: S310 - loopback-only smoke endpoint
                if 200 <= response.status < 300:
                    return
        except (urllib.error.URLError, TimeoutError):
            pass
        time.sleep(2)
    _show_diagnostics(env, service)
    raise RuntimeError(f"{service} did not become healthy at {url}")


def _verify_runtime(env: Mapping[str, str], service: str) -> None:
    container_id = _capture((*COMPOSE, "ps", "-q", service), env=env)
    if not container_id:
        raise RuntimeError(f"{service} container is not running")

    image_id = _capture(("docker", "inspect", container_id, "--format", "{{.Image}}"), env=env)
    image_user = _capture(("docker", "image", "inspect", image_id, "--format", "{{.Config.User}}"), env=env)
    if image_user not in {"10001", "10001:10001"}:
        raise RuntimeError(f"{service} image user is {image_user!r}, expected 10001")

    if _capture((*COMPOSE, "exec", "-T", service, "id", "-u"), env=env) != "10001":
        raise RuntimeError(f"{service} runtime UID is not 10001")
    if _capture((*COMPOSE, "exec", "-T", service, "id", "-g"), env=env) != "10001":
        raise RuntimeError(f"{service} runtime GID is not 10001")

    read_only = _capture(("docker", "inspect", container_id, "--format", "{{.HostConfig.ReadonlyRootfs}}"), env=env)
    if read_only.lower() != "true":
        raise RuntimeError(f"{service} root filesystem is not read-only")

    cap_drop = json.loads(
        _capture(("docker", "inspect", container_id, "--format", "{{json .HostConfig.CapDrop}}"), env=env) or "[]"
    )
    if "ALL" not in cap_drop:
        raise RuntimeError(f"{service} does not drop all Linux capabilities")

    security_options = json.loads(
        _capture(("docker", "inspect", container_id, "--format", "{{json .HostConfig.SecurityOpt}}"), env=env) or "[]"
    )
    if "no-new-privileges:true" not in security_options:
        raise RuntimeError(f"{service} is missing no-new-privileges")


def _verify_writable_boundaries(env: Mapping[str, str]) -> None:
    unexpected_write = _run(
        (*COMPOSE, "exec", "-T", "web", "sh", "-c", "touch /app/write-should-fail"),
        env=env,
        check=False,
    )
    if unexpected_write.returncode == 0:
        raise RuntimeError("web container unexpectedly wrote to the read-only application filesystem")

    _run((*COMPOSE, "exec", "-T", "web", "sh", "-c", "touch /tmp/write-ok && rm /tmp/write-ok"), env=env)
    _run((*COMPOSE, "exec", "-T", "api", "sh", "-c", "touch /data/write-ok && rm /data/write-ok"), env=env)


def _verify_installed_packages(env: Mapping[str, str]) -> None:
    for service in ("api", "web"):
        _run((*COMPOSE, "exec", "-T", service, "python", "-m", "pip", "check"), env=env)
        _run(
            (*COMPOSE, "exec", "-T", service, "python", "scripts/dependencies/verify_installed_packages.py"),
            env=env,
        )


def main() -> int:
    base_env = os.environ.copy()
    base_env["COMPOSE_DISABLE_ENV_FILE"] = "1"

    _run((sys.executable, "scripts/dependencies/verify_container_lock.py"))
    _verify_missing_secret_is_rejected(base_env)

    env = dict(base_env)
    env["MODACCT_JWT_SECRET_KEY"] = secrets.token_urlsafe(48)

    try:
        _run((*COMPOSE, "config"), env=env)
        _run((*COMPOSE, "up", "-d", "--build"), env=env)
        for service, url in HEALTH_ENDPOINTS:
            _wait_for_health(env, service, url)
        for service in ("api", "web"):
            _verify_runtime(env, service)
        _verify_writable_boundaries(env)
        _verify_installed_packages(env)
        print("container-smoke: PASS")
        return 0
    finally:
        _run((*COMPOSE, "down", "-v", "--remove-orphans"), env=env, check=False)


if __name__ == "__main__":
    raise SystemExit(main())
