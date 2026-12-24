#!/usr/bin/env python3
"""Static scalability & container-hardening audit for Metsié-Maya (Phase 7 gate)."""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ERRORS: list[str] = []


def check_dockerfiles() -> None:
    backend_df = (ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    frontend_df = (ROOT / "frontend" / "Dockerfile").read_text(encoding="utf-8")

    for name, content in [("backend/Dockerfile", backend_df), ("frontend/Dockerfile", frontend_df)]:
        if name == "backend/Dockerfile" and "USER " not in content:
            ERRORS.append(f"{name}: missing non-root USER directive")
        if name == "backend/Dockerfile" and "uv sync --frozen" not in content:
            ERRORS.append(f"{name}: must install dependencies with frozen lockfile (uv sync --frozen)")
        if name == "frontend/Dockerfile" and "npm ci" not in content:
            ERRORS.append(f"{name}: must install dependencies with npm ci")
        if name == "frontend/Dockerfile" and "nginx-unprivileged" not in content and "USER " not in content:
            ERRORS.append(f"{name}: must run as non-root user or nginx-unprivileged")


def check_compose() -> None:
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    # Ensure Postgres is never bound on all interfaces (0.0.0.0:5432 or plain "5432:5432").
    if re.search(r'^\s*-\s*["\']?(?:0\.0\.0\.0:)?(?:\$\{[^}]+\}|5432):5432["\']?\s*$', compose, re.M):
        ERRORS.append("docker-compose.yml: db port must bind strictly to 127.0.0.1")
    if "mem_limit:" not in compose:
        ERRORS.append("docker-compose.yml: missing mem_limit guardrails")
    if "service_completed_successfully" not in compose:
        ERRORS.append("docker-compose.yml: api/worker must wait for one-shot migrate job")


def check_body_limit_alignment() -> None:
    nginx = (ROOT / "frontend" / "nginx.conf").read_text(encoding="utf-8")
    settings = (ROOT / "backend" / "config" / "settings" / "base.py").read_text(encoding="utf-8")

    nginx_match = re.search(r"client_max_body_size\s+(\d+)m\s*;", nginx)
    django_match = re.search(r"DATA_UPLOAD_MAX_MEMORY_SIZE\s*=\s*(\d+)\s*\*\s*(\d+)", settings)
    if not nginx_match:
        ERRORS.append("frontend/nginx.conf: missing client_max_body_size")
    if not django_match:
        ERRORS.append("backend/config/settings/base.py: missing DATA_UPLOAD_MAX_MEMORY_SIZE")
    if nginx_match and django_match:
        nginx_bytes = int(nginx_match.group(1)) * 1024 * 1024
        django_bytes = int(django_match.group(1)) * int(django_match.group(2))
        if nginx_bytes != django_bytes:
            ERRORS.append(
                f"Body size mismatch: nginx={nginx_bytes} bytes vs django={django_bytes} bytes"
            )


def check_backend_python() -> None:
    for path in sorted((ROOT / "backend").rglob("*.py")):
        if ".venv" in path.parts or "migrations" in path.parts or "scripts" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=str(path))
        rel = path.relative_to(ROOT)

        for node in ast.walk(tree):
            # Flag blocking calls inside async def handlers.
            if isinstance(node, ast.AsyncFunctionDef):
                for child in ast.walk(node):
                    if isinstance(child, ast.Call):
                        name = ""
                        if isinstance(child.func, ast.Attribute):
                            name = child.func.attr
                        elif isinstance(child.func, ast.Name):
                            name = child.func.id
                        if name in {"sleep", "open", "urlopen"} and not (
                            isinstance(child.func, ast.Attribute)
                            and isinstance(child.func.value, ast.Name)
                            and child.func.value.id == "asyncio"
                        ):
                            ERRORS.append(f"{rel}:{child.lineno}: potential blocking call '{name}' in async def")

            # Flag DRF views that explicitly disable pagination.
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "pagination_class":
                        if isinstance(node.value, ast.Constant) and node.value.value is None:
                            ERRORS.append(f"{rel}:{node.lineno}: pagination_class = None is forbidden")

        # Flag star-import references to underscore-prefixed helpers in settings modules.
        if path.parts[-3:] == ("config", "settings", "dev.py") or path.parts[-3:] == (
            "config",
            "settings",
            "prod.py",
        ):
            if re.search(r"\b_env_(bool|list)\(", text):
                ERRORS.append(f"{rel}: calls private _env_* helper not exported by star import")


def check_db_defaults() -> None:
    settings = (ROOT / "backend" / "config" / "settings" / "base.py").read_text(encoding="utf-8")
    for required in ("statement_timeout", "lock_timeout", "idle_in_transaction_session_timeout"):
        if required not in settings:
            ERRORS.append(f"backend/config/settings/base.py: missing PostgreSQL {required}")


def main() -> int:
    check_dockerfiles()
    check_compose()
    check_body_limit_alignment()
    check_backend_python()
    check_db_defaults()

    if ERRORS:
        print("SCALABILITY AUDIT FAILED:")
        for err in ERRORS:
            print(f"  - {err}")
        return 1

    print("SCALABILITY AUDIT PASSED: all static Phase 1-6 checks green.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
