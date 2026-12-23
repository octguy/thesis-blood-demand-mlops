"""Regenerate the hashes of requirements.lock.txt from the PyPI JSON API, for the versions already pinned there.

    python tools/lock_hashes.py            # compare with the file: exit 0 when identical, 1 when not
    python tools/lock_hashes.py --write    # rewrite the pins and hashes, keep the header

Versions are never changed here. For each pin the hashes of the wheels that fit Linux with glibc on x86_64 and
aarch64 under CPython 3.12 are kept. A pin that PyPI only has as source keeps the hash of its source archive (pip builds
it); any other pin without such a wheel is reported, never skipped in silence.
Standard library and `packaging` only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from packaging.tags import compatible_tags, cpython_tags
from packaging.utils import parse_wheel_filename

LOCK = Path(__file__).resolve().parents[1] / "requirements.lock.txt"
PIN = re.compile(r"^([A-Za-z0-9._-]+)==([^\s;\\]+)")


def supported() -> set:
    """Tags a CPython 3.12 on glibc 2.36 (Debian bookworm, the base image) accepts, both architectures."""
    tags = set()
    for arch in ("x86_64", "aarch64"):
        platforms = [f"manylinux_2_{n}_{arch}" for n in range(36, 4, -1)] + [f"manylinux2014_{arch}", f"linux_{arch}"]
        if arch == "x86_64":
            platforms += ["manylinux2010_x86_64", "manylinux1_x86_64"]
        tags |= set(cpython_tags((3, 12), platforms=platforms))
        tags |= set(compatible_tags((3, 12), "cp312", platforms))
    return tags


def wheel_hashes(name: str, version: str, files: list[dict], tags: set) -> list[str]:
    found = {f["digests"]["sha256"] for f in files
             if f["packagetype"] == "bdist_wheel" and parse_wheel_filename(f["filename"])[3] & tags}
    if not found and all(f["packagetype"] == "sdist" for f in files):
        found = {f["digests"]["sha256"] for f in files}
    if not found:
        raise SystemExit(f"{name}=={version}: no wheel for Linux and CPython 3.12 on PyPI")
    return sorted(found)


def fetch(pin: tuple[str, str]) -> list[dict]:
    with urllib.request.urlopen(f"https://pypi.org/pypi/{pin[0]}/{pin[1]}/json", timeout=60) as reply:  # noqa: S310
        return json.load(reply)["urls"]


def parse(text: str) -> tuple[str, dict]:
    """Header comment, and {(name, version): sorted hashes}."""
    lines = text.splitlines(keepends=True)
    start = next(i for i, line in enumerate(lines) if PIN.match(line))
    pins, current = {}, None
    for line in lines[start:]:
        if m := PIN.match(line):
            current = (m[1], m[2])
            pins[current] = []
        for h in re.findall(r"--hash=sha256:([0-9a-f]{64})", line):
            pins[current].append(h)
    return "".join(lines[:start]), {k: sorted(v) for k, v in pins.items()}


def render(header: str, pins: dict) -> str:
    return header + "".join(
        f"{name}=={version} \\\n" + " \\\n".join(f"    --hash=sha256:{h}" for h in hashes) + "\n"
        for (name, version), hashes in pins.items()
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--lock", type=Path, default=LOCK)
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    header, old = parse(args.lock.read_text(encoding="utf-8"))
    tags = supported()
    with ThreadPoolExecutor(8) as pool:
        files = dict(zip(old, pool.map(fetch, old)))
    new = {pin: wheel_hashes(*pin, files[pin], tags) for pin in old}
    changed = [pin for pin in old if old[pin] != new[pin]]
    for name, version in changed:
        gone, added = set(old[name, version]) - set(new[name, version]), set(new[name, version]) - set(old[name, version])
        print(f"{name}=={version}: {len(gone)} hashes not found again, {len(added)} new")
    print(f"{len(old)} pins, {sum(map(len, new.values()))} hashes, {len(changed)} pins differ")
    if args.write:
        args.lock.write_text(render(header, new), encoding="utf-8")
    return 1 if changed else 0


if __name__ == "__main__":
    sys.exit(main())
