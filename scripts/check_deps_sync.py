#!/usr/bin/env python3
"""Check that requirements/*.txt pins match the pyproject.toml dependency pins.

The project keeps two sources of truth for dependencies:

  * requirements/{base,fastapi,production,test}.txt -- the ``pip install -r``
    flow documented in README.md (also used by the Dockerfiles)
  * pyproject.toml ([project.dependencies] + [dependency-groups] dev) -- the
    ``uv sync`` flow

This script verifies the two cannot silently diverge. It is stdlib-only
(``tomllib``, Python >= 3.11) so CI can run it without installing anything.

Semantics mirror the documented install order in README.md:

  * runtime: base -> fastapi -> production, in that order. When a package is
    pinned in more than one file the later file wins (pip installs each -r
    sequentially without unified resolution, so the last one overwrites, e.g.
    httpx==0.27.0 in fastapi.txt is superseded by httpx==0.28.1 in
    production.txt). The union must equal [project.dependencies].
  * dev: requirements/test.txt minus the runtime packages it pulls in via
    ``-r base.txt`` / ``-r fastapi.txt`` must equal [dependency-groups] dev.

Usage: python scripts/check_deps_sync.py [repo-root]

Exit codes: 0 = in sync, 1 = drift detected, 2 = malformed input.
"""

from __future__ import annotations

import re
import sys
import tomllib
from pathlib import Path

PIN_RE = re.compile(r"^([A-Za-z0-9._-]+)(\[[^\]]*\])?==(\S+)$")

RUNTIME_FILES = ("base.txt", "fastapi.txt", "production.txt")
DEV_FILE = "test.txt"


def normalize_name(name: str) -> str:
    """PEP 503 normalization: lowercase, runs of [-_.] collapse to '-'.

    Keeps the comparison robust against cosmetic differences (e.g. PyJWT vs
    pyjwt) while still flagging real changes to the pin or extras.
    """
    return re.sub(r"[-_.]+", "-", name).lower()


def parse_pin(pin: str) -> tuple[str, str]:
    """Parse a single 'name[extras]==version' pin.

    Returns (normalized_name, raw_pin) where raw_pin uses the normalized name
    but preserves extras and version exactly (e.g. "uvicorn[standard]==0.29.0").
    Normalizing the name means casing/separator differences between the two
    files do not false-positive; extras and version still compare exactly.
    """
    match = PIN_RE.match(pin.strip())
    if not match:
        raise ValueError(f"cannot parse pin {pin!r} (expected name[extras]==version)")
    name, extras, version = match.groups()
    key = normalize_name(name)
    return key, f"{key}{extras or ''}=={version}"


def parse_requirements(path: Path, _seen: set[Path] | None = None) -> dict[str, str]:
    """Parse a requirements file into {normalized_name: raw_pin}.

    Recursively expands ``-r <file>`` includes; comments, blank lines and pip
    option lines (e.g. ``--index-url``) are ignored. Raises OSError/ValueError
    on missing files or malformed pins; callers map that to exit code 2.
    """
    if _seen is None:
        _seen = set()
    if path in _seen:
        return {}
    _seen.add(path)
    pins: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("-r "):
            ref = stripped[3:].strip()
            pins.update(parse_requirements(path.parent / ref, _seen))
            continue
        if stripped.startswith("-"):
            continue
        key, raw = parse_pin(stripped)
        pins[key] = raw
    return pins


def parse_direct_pins(path: Path) -> dict[str, str]:
    pins: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", "-")):
            continue
        key, raw = parse_pin(stripped)
        pins[key] = raw
    return pins


def parse_pyproject(pyproject: Path) -> tuple[dict[str, str], dict[str, str]]:
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    runtime: dict[str, str] = {}
    for pin in data.get("project", {}).get("dependencies", []):
        key, raw = parse_pin(pin)
        runtime[key] = raw
    dev: dict[str, str] = {}
    for pin in data.get("dependency-groups", {}).get("dev", []):
        key, raw = parse_pin(pin)
        dev[key] = raw
    return runtime, dev


def diff(
    label: str,
    requirements: dict[str, str],
    pyproject: dict[str, str],
    problems: list[str],
) -> None:
    for key in sorted(set(requirements) | set(pyproject)):
        if key not in requirements:
            problems.append(
                f"[{label}] {key} ({pyproject[key]}): in pyproject.toml but missing from requirements/*.txt"
            )
        elif key not in pyproject:
            problems.append(
                f"[{label}] {key} ({requirements[key]}): in requirements/*.txt but missing from pyproject.toml"
            )
        elif requirements[key] != pyproject[key]:
            problems.append(
                f"[{label}] {key}: pin mismatch - requirements/*.txt={requirements[key]}, pyproject.toml={pyproject[key]}"
            )


def main(argv: list[str]) -> int:
    repo_root = (
        Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parent.parent
    )
    reqs_dir = repo_root / "requirements"
    pyproject = repo_root / "pyproject.toml"

    try:
        runtime: dict[str, str] = {}
        for fname in RUNTIME_FILES:
            f = reqs_dir / fname
            if not f.exists():
                print(f"error: missing requirements file: {f}")
                return 2
            runtime.update(parse_requirements(f))

        dev_file = reqs_dir / DEV_FILE
        if not dev_file.exists():
            print(f"error: missing requirements file: {dev_file}")
            return 2
        dev = parse_requirements(dev_file)
        dev_direct = parse_direct_pins(dev_file)
    except (OSError, ValueError) as exc:
        print(f"error: cannot parse requirements files: {exc}")
        return 2

    try:
        runtime_py, dev_py = parse_pyproject(pyproject)
    except (OSError, tomllib.TOMLDecodeError, ValueError) as exc:
        print(f"error: cannot parse pyproject.toml: {exc}")
        return 2

    problems: list[str] = []

    for key in runtime:
        dev.pop(key, None)
    for key, raw in dev_direct.items():
        runtime_pin = runtime.get(key)
        if runtime_pin is not None and raw != runtime_pin:
            problems.append(
                f"[dev] {key}: test.txt re-pins a runtime package differently "
                f"(test.txt={raw}, runtime={runtime_pin}); the pyproject dev "
                f"group cannot override a project dependency - align the pins"
            )

    diff("runtime", runtime, runtime_py, problems)
    diff("dev", dev, dev_py, problems)

    if problems:
        print(
            "Dependency drift detected between requirements/*.txt and pyproject.toml:"
        )
        for p in problems:
            print(f"  - {p}")
        print(
            "Keep both sources of truth in sync: requirements/*.txt is the pip/Dockerfile "
            "flow, pyproject.toml is the uv sync flow."
        )
        return 1

    print(
        f"OK: requirements/*.txt and pyproject.toml are in sync "
        f"({len(runtime)} runtime + {len(dev)} dev pins)."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
