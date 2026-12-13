from __future__ import annotations
import argparse, json, sys
from pathlib import Path

MAX_BYTES = 2_000_000

def load(path):
    raw = Path(path).read_bytes()
    if len(raw) > MAX_BYTES:
        raise ValueError(f"{path}: exceeds 2 MB")
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result
    value = json.loads(
        raw.decode("utf-8", "strict"),
        object_pairs_hook=pairs,
        parse_constant=lambda token: (_ for _ in ()).throw(ValueError(f"invalid number: {token}")),
    )
    if not isinstance(value, dict):
        raise ValueError(f"{path}: expected object")
    return value

def verify(inventory, baseline):
    packages, expectations = inventory.get("packages"), baseline.get("expectations")
    if not isinstance(packages, list) or not isinstance(expectations, list):
        raise ValueError("packages and expectations must be arrays")
    installed = {}
    for index, package in enumerate(packages):
        if not isinstance(package, dict) or not all(
            isinstance(package.get(key), str) and package[key]
            for key in ("name", "version", "ecosystem")
        ):
            raise ValueError(f"packages[{index}] requires name/version/ecosystem")
        installed.setdefault((package["ecosystem"], package["name"]), set()).add(package["version"])
    results = []
    seen_expectations = set()
    for index, expectation in enumerate(expectations):
        if not isinstance(expectation, dict) or not all(
            isinstance(expectation.get(key), str) and expectation[key]
            for key in ("name", "ecosystem", "expected_version")
        ):
            raise ValueError(f"expectations[{index}] malformed")
        key = (expectation["ecosystem"], expectation["name"])
        if key in seen_expectations:
            raise ValueError(f"duplicate package expectation: {key[0]}:{key[1]}")
        seen_expectations.add(key)
        observed = sorted(installed.get(key, set()))
        status = "inconclusive" if not observed else (
            "matches_expected" if expectation["expected_version"] in observed else "differs_from_expected"
        )
        results.append({
            "name": expectation["name"],
            "ecosystem": expectation["ecosystem"],
            "expected_version": expectation["expected_version"],
            "observed_versions": observed,
            "status": status,
            "comparison": "exact_string",
            "limitations": [
                "Vendor backports and distro version semantics are not evaluated.",
                "No running-process or configuration verification is performed.",
            ],
        })
    results.sort(key=lambda item: (item["ecosystem"], item["name"]))
    return {"schema_version": "1.0", "mode": "offline_inventory_verification", "system_mutation": False, "results": results}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", required=True)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--out")
    args = parser.parse_args()
    try:
        output = json.dumps(verify(load(args.inventory), load(args.baseline)), indent=2, sort_keys=True) + "\n"
        if args.out:
            Path(args.out).write_text(output, encoding="utf-8")
        else:
            print(output, end="")
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"patch-verify: refused: {exc}", file=sys.stderr)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
