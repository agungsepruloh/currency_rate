#!/usr/bin/env python3
"""Pick the modules this run can install and test, and say what it had to drop.

A module is only testable when its whole dependency closure resolves: inside this
repository, inside the Odoo checkout, or inside a sibling repository that the
workflow checked out. After the consolidation several dependencies live in other
private repositories, so a run without those checkouts would fail at install time
on a missing module and look like a defect in this repository.

Everything printed as `warning::` is a suite that did not run, naming the dependency
that blocked it, so a green run never means "skipped silently".

Usage:
    odoo_tests.py [--format github|json] <addons-dir> [<addons-dir> ...]

The current directory is the repository root; every addons dir given on the command
line is searched for extra modules (siblings, then the Odoo checkout).
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import sys

ROOT = os.getcwd()
INTEGRATION_RE = re.compile(r"\b(HttpCase|Form\s*\(|start_tour|ChromeBrowser|tour_)")


def manifest(path: str) -> dict:
    try:
        data = ast.literal_eval(open(path, encoding="utf-8").read())
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def scan(directory: str) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    if not os.path.isdir(directory):
        return found
    for entry in sorted(os.listdir(directory)):
        path = os.path.join(directory, entry, "__manifest__.py")
        if os.path.isfile(path):
            found[entry] = [d for d in manifest(path).get("depends", []) if isinstance(d, str)]
    return found


def has_tests(module: str) -> tuple[bool, bool]:
    """(unit tests?, integration tests?) for one module."""
    unit = integration = False
    base = os.path.join(ROOT, module)
    for dirpath, _, files in os.walk(base):
        if os.sep + "tests" not in dirpath:
            continue
        for name in files:
            if not (name.startswith("test_") and name.endswith(".py")):
                continue
            unit = True
            try:
                source = open(os.path.join(dirpath, name), encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            if INTEGRATION_RE.search(source):
                integration = True
    return unit, integration


def closure(module: str, manifests: dict[str, list[str]], available: set[str]) -> tuple[bool, str]:
    seen, stack = set(), [module]
    while stack:
        current = stack.pop()
        if current in seen:
            continue
        seen.add(current)
        if current not in available:
            return False, current
        stack.extend(manifests.get(current, []))
    return True, ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("addons", nargs="*", help="sibling and Odoo addons directories")
    ap.add_argument("--format", default="github", choices=["github", "json"])
    args = ap.parse_args()

    local = scan(ROOT)
    if not local:
        print("No module in this repository on this branch — nothing to test.")
        if args.format == "github":
            for key in ("install", "unit", "integration", "unit_tags", "integration_tags"):
                print(f"{key}=")
        return 0

    external: dict[str, list[str]] = {}
    for directory in args.addons:
        external.update(scan(directory))
    available = set(local) | set(external)
    manifests = {**external, **local}

    installable, skipped = [], []
    for module in sorted(local):
        ok, missing = closure(module, manifests, available)
        if ok:
            installable.append(module)
        else:
            skipped.append((module, missing))

    unit, integration = [], []
    for module in installable:
        has_unit, has_integration = has_tests(module)
        if has_unit:
            unit.append(module)
        if has_integration:
            integration.append(module)

    if args.format == "json":
        print(json.dumps({"install": installable, "unit": unit, "integration": integration,
                          "skipped": skipped}, indent=1))
        return 0

    for module, missing in skipped:
        print(f"::warning title=Suite skipped::{module} needs '{missing}', which is not in this "
              f"repository, the Odoo checkout, or a checked-out sibling — its tests did not run.")
    unit_tags = ",".join(f"/{m}" for m in unit)
    integration_tags = ",".join(f"+post_install,/{m}" for m in integration)
    print(f"install={','.join(installable)}")
    print(f"unit={','.join(unit)}")
    print(f"integration={','.join(integration)}")
    print(f"unit_tags={unit_tags}")
    print(f"integration_tags={integration_tags}")
    print(f"skipped={','.join(m for m, _ in skipped)}")
    print(f"{len(installable)}/{len(local)} module(s) installable, {len(unit)} with unit tests, "
          f"{len(integration)} with integration tests", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
