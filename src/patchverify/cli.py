from __future__ import annotations
import argparse, json, math, platform, shutil, subprocess, sys
from pathlib import Path

MAX_BYTES = 2_000_000
MANAGERS = {
    "dpkg": ("dpkg-query", ["-W", "-f=\${binary:Package}\\t\${Version}\\t\${Architecture}\\n"], "deb"),
    "rpm": ("rpm", ["-qa", "--qf", "%{NAME}\\t%{VERSION}-%{RELEASE}\\t%{ARCH}\\n"], "rpm"),
    "pacman": ("pacman", ["-Q"], "arch"),
}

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

def collect_system_inventory(manager="auto", timeout=30):
    if platform.system() != "Linux":
        raise ValueError("system inventory is supported only on Linux")
    if not isinstance(manager, str) or (manager != "auto" and manager not in MANAGERS):
        supported = ", ".join(("auto", *MANAGERS))
        raise ValueError(f"unsupported package manager {manager!r}; choose one of: {supported}")
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or not math.isfinite(timeout)
        or timeout <= 0
    ):
        raise ValueError("timeout must be a finite positive number of seconds")

    choices = list(MANAGERS) if manager == "auto" else [manager]
    available = [(name, shutil.which(MANAGERS[name][0])) for name in choices]
    available = [(name, executable) for name, executable in available if executable]
    if not available:
        raise ValueError(f"no requested package manager found: {manager}")
    if manager == "auto" and len(available) > 1:
        raise ValueError("multiple package managers detected; select one explicitly with --manager")
    name, executable = available[0]
    _, arguments, ecosystem = MANAGERS[name]
    try:
        completed = subprocess.run(
            [executable, *arguments],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="strict",
            timeout=timeout,
            shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"{name} inventory query exceeded {timeout}s") from exc
    except (OSError, subprocess.CalledProcessError, UnicodeError) as exc:
        raise ValueError(f"{name} inventory query failed: {exc}") from exc
    packages = []
    for line_number, line in enumerate(completed.stdout.splitlines(), 1):
        if not line.strip():
            continue
        if name == "pacman":
            parts = line.split()
            if len(parts) != 2:
                raise ValueError(f"unexpected pacman output on line {line_number}")
            package_name, version = parts
            architecture = None
        else:
            parts = line.split("\\t")
            if len(parts) != 3 or not all(parts):
                raise ValueError(f"unexpected {name} output on line {line_number}")
            package_name, version, architecture = parts
            if name == "dpkg" and ":" in package_name:
                package_name = package_name.rsplit(":", 1)[0]
        packages.append({
            "name": package_name,
            "version": version,
            "ecosystem": ecosystem,
            "architecture": architecture,
            "source_manager": name,
        })
    packages.sort(key=lambda item: (item["ecosystem"], item["name"], item["architecture"] or "", item["version"]))
    return {"packages": packages, "source": {"manager": name, "read_only": True}}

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
    parser.add_argument("--inventory")
    parser.add_argument("--system", action="store_true", help="collect local Linux package inventory read-only")
    parser.add_argument("--manager", choices=["auto", "dpkg", "rpm", "pacman"], default="auto")
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--out")
    args = parser.parse_args()
    try:
        if args.system == bool(args.inventory):
            raise ValueError("provide exactly one of --system or --inventory")
        inventory = collect_system_inventory(args.manager) if args.system else load(args.inventory)
        result = verify(inventory, load(args.baseline))
        output = json.dumps(result, indent=2, sort_keys=True) + "\\n"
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
