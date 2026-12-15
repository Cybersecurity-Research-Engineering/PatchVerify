from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from patchverify.cli import collect_system_inventory

manager = os.environ.get("MANAGER")
if manager not in {"dpkg", "rpm", "pacman"}:
    raise SystemExit("MANAGER must be dpkg, rpm, or pacman")

inventory = collect_system_inventory(manager)
if inventory.get("complete") is not True:
    raise SystemExit("native inventory is not marked complete")
bash = next(
    (
        item for item in inventory["packages"]
        if item["name"] == "bash" and item["state"] == "installed"
    ),
    None,
)
if bash is None:
    raise SystemExit("expected bash package was not observed")

expectation = {
    "name": bash["name"],
    "ecosystem": bash["ecosystem"],
    "expected_version": bash["version"],
    "expected_state": "installed",
}
if bash.get("architecture") is not None:
    expectation["architecture"] = bash["architecture"]

baseline_path = Path("/tmp/patchverify-baseline.json")
result_path = Path("/tmp/patchverify-result.json")
baseline_path.write_text(
    json.dumps({"expectations": [expectation]}),
    encoding="utf-8",
)
cli_path = Path("/workspace/src/patchverify/cli.py")
subprocess.run(
    [
        sys.executable,
        str(cli_path),
        "--system",
        "--manager",
        manager,
        "--baseline",
        str(baseline_path),
        "--out",
        str(result_path),
    ],
    check=True,
    timeout=30,
)
report = json.loads(result_path.read_text(encoding="utf-8"))
summary = report["summary"]
if report.get("system_mutation") is not False:
    raise SystemExit("PatchVerify did not report read-only operation")
if summary != {
    "matches_expected": 1,
    "differs_from_expected": 0,
    "inconclusive": 0,
}:
    raise SystemExit(f"unexpected native package verification summary: {summary}")
print(f"PASS: {manager} native package inventory and verification")
