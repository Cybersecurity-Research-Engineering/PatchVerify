from __future__ import annotations

import argparse
import json
import math
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

MAX_BYTES = 2_000_000
MANAGERS = {
    "dpkg": (
        "dpkg-query",
        [
            "-W",
            "-f=" + chr(36) + "{binary:Package}\t" + chr(36) + "{Version}\t"
            + chr(36) + "{Architecture}\t" + chr(36) + "{db:Status-Abbrev}\n",
        ],
        "deb",
    ),
    "rpm": (
        "rpm",
        ["-qa", "--qf", "%{NAME}\t%{EPOCHNUM}:%{VERSION}-%{RELEASE}\t%{ARCH}\n"],
        "rpm",
    ),
    "pacman": ("pacman", ["-Q"], "arch"),
}
PACKAGE_STATES = {"installed", "not_installed", "partially_installed", "unknown"}
VERSION_SCHEMES = {"debian", "rpm", "arch", "exact"}


class ComparisonUnavailable(ValueError):
    """The package version cannot be compared safely with the selected scheme."""


def reject_json_constant(token: str) -> None:
    raise ValueError(f"non-standard JSON numeric constant: {token}")


def load(path: str | Path) -> dict[str, Any]:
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
        parse_constant=reject_json_constant,
    )
    if not isinstance(value, dict):
        raise ValueError(f"{path}: expected JSON object")
    return value


def _cmp(left: Any, right: Any) -> int:
    return (left > right) - (left < right)


def _split_epoch(value: str) -> tuple[int, str]:
    if ":" in value:
        epoch, rest = value.split(":", 1)
        if not epoch.isdigit():
            raise ComparisonUnavailable(f"invalid numeric epoch: {value!r}")
        return int(epoch), rest
    return 0, value


def _debian_order_char(char: str) -> int:
    if char == "~":
        return -1
    if not char:
        return 0
    code = ord(char)
    return code if char.isalpha() else code + 256


def _debian_part_compare(left: str, right: str) -> int:
    i = j = 0
    while i < len(left) or j < len(right):
        while (
            (i < len(left) and not left[i].isdigit())
            or (j < len(right) and not right[j].isdigit())
        ):
            left_char = left[i] if i < len(left) and not left[i].isdigit() else ""
            right_char = right[j] if j < len(right) and not right[j].isdigit() else ""
            result = _cmp(
                _debian_order_char(left_char),
                _debian_order_char(right_char),
            )
            if result:
                return result
            if left_char:
                i += 1
            if right_char:
                j += 1

        while i < len(left) and left[i] == "0":
            i += 1
        while j < len(right) and right[j] == "0":
            j += 1

        left_end, right_end = i, j
        while left_end < len(left) and left[left_end].isdigit():
            left_end += 1
        while right_end < len(right) and right[right_end].isdigit():
            right_end += 1
        left_digits = left[i:left_end]
        right_digits = right[j:right_end]
        result = _cmp(len(left_digits), len(right_digits))
        if not result:
            result = _cmp(left_digits, right_digits)
        if result:
            return result
        i, j = left_end, right_end
    return 0


def compare_debian_versions(left: str, right: str) -> int:
    left_epoch, left_rest = _split_epoch(left)
    right_epoch, right_rest = _split_epoch(right)
    result = _cmp(left_epoch, right_epoch)
    if result:
        return result
    if "-" in left_rest:
        left_upstream, left_revision = left_rest.rsplit("-", 1)
    else:
        left_upstream, left_revision = left_rest, "0"
    if "-" in right_rest:
        right_upstream, right_revision = right_rest.rsplit("-", 1)
    else:
        right_upstream, right_revision = right_rest, "0"
    if not left_upstream or not right_upstream:
        raise ComparisonUnavailable("Debian upstream version must not be empty")
    result = _debian_part_compare(left_upstream, right_upstream)
    return result or _debian_part_compare(left_revision, right_revision)


def _rpm_segment_compare(left: str, right: str) -> int:
    i = j = 0
    while i < len(left) or j < len(right):
        while i < len(left) and not left[i].isalnum() and left[i] not in "~^":
            i += 1
        while j < len(right) and not right[j].isalnum() and right[j] not in "~^":
            j += 1

        if (i < len(left) and left[i] == "~") or (j < len(right) and right[j] == "~"):
            if i >= len(left) or left[i] != "~":
                return 1
            if j >= len(right) or right[j] != "~":
                return -1
            i += 1
            j += 1
            continue

        if (i < len(left) and left[i] == "^") or (j < len(right) and right[j] == "^"):
            if i >= len(left):
                return -1
            if j >= len(right):
                return 1
            if left[i] != "^":
                return 1
            if right[j] != "^":
                return -1
            i += 1
            j += 1
            continue

        if i >= len(left) or j >= len(right):
            break

        left_numeric = left[i].isdigit()
        right_numeric = right[j].isdigit()
        if left_numeric and not right_numeric:
            return 1
        if right_numeric and not left_numeric:
            return -1

        left_end, right_end = i, j
        if left_numeric:
            while left_end < len(left) and left[left_end].isdigit():
                left_end += 1
            while right_end < len(right) and right[right_end].isdigit():
                right_end += 1
            left_segment = left[i:left_end].lstrip("0") or "0"
            right_segment = right[j:right_end].lstrip("0") or "0"
            result = _cmp(len(left_segment), len(right_segment)) or _cmp(
                left_segment, right_segment
            )
        else:
            while left_end < len(left) and left[left_end].isalpha():
                left_end += 1
            while right_end < len(right) and right[right_end].isalpha():
                right_end += 1
            result = _cmp(left[i:left_end], right[j:right_end])
        if result:
            return result
        i, j = left_end, right_end

    if i >= len(left) and j >= len(right):
        return 0
    return -1 if i >= len(left) else 1


def _split_evr(value: str) -> tuple[int, str, str | None]:
    epoch, rest = _split_epoch(value)
    if "-" in rest:
        version, release = rest.rsplit("-", 1)
        if not version or not release:
            raise ComparisonUnavailable(f"invalid EVR version: {value!r}")
        return epoch, version, release
    if not rest:
        raise ComparisonUnavailable("version component must not be empty")
    return epoch, rest, None


def compare_rpm_versions(left: str, right: str) -> int:
    left_epoch, left_version, left_release = _split_evr(left)
    right_epoch, right_version, right_release = _split_evr(right)
    result = _cmp(left_epoch, right_epoch) or _rpm_segment_compare(left_version, right_version)
    if result:
        return result
    if left_release is None and right_release is None:
        return 0
    if left_release is None or right_release is None:
        raise ComparisonUnavailable("RPM comparison requires a release on both versions or neither")
    return _rpm_segment_compare(left_release, right_release)


def compare_arch_versions(left: str, right: str) -> int:
    left_epoch, left_version, left_release = _split_evr(left)
    right_epoch, right_version, right_release = _split_evr(right)
    result = _cmp(left_epoch, right_epoch) or _rpm_segment_compare(left_version, right_version)
    if result:
        return result
    # ALPM compares pkgrel only when both versions include it.
    if left_release is None or right_release is None:
        return 0
    return _rpm_segment_compare(left_release, right_release)


def _scheme_for(ecosystem: str, override: str | None) -> str:
    if override is not None:
        if not isinstance(override, str) or override not in VERSION_SCHEMES:
            raise ComparisonUnavailable(f"unsupported version_scheme {override!r}")
        return override
    base = ecosystem.split(":", 1)[0].strip().casefold()
    if base in {"deb", "debian", "ubuntu", "raspbian"}:
        return "debian"
    if base in {"rpm", "rhel", "red hat", "rocky linux", "almalinux", "fedora"}:
        return "rpm"
    if base in {"arch", "arch linux"}:
        return "arch"
    raise ComparisonUnavailable(f"no native version comparator for ecosystem {ecosystem!r}")


def compare_versions(left: str, right: str, scheme: str) -> int:
    if not isinstance(left, str) or not isinstance(right, str) or not left or not right:
        raise ComparisonUnavailable("versions must be non-empty strings")
    comparators = {
        "debian": compare_debian_versions,
        "rpm": compare_rpm_versions,
        "arch": compare_arch_versions,
        "exact": lambda a, b: _cmp(a, b),
    }
    comparator = comparators.get(scheme)
    if comparator is None:
        raise ComparisonUnavailable(f"unsupported version scheme: {scheme!r}")
    return comparator(left, right)


def collect_system_inventory(manager: str = "auto", timeout: float = 30) -> dict[str, Any]:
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
            state = "installed"
        elif name == "dpkg":
            parts = line.split("\t", 3)
            if len(parts) != 4 or not all(parts[:3]):
                raise ValueError(f"unexpected dpkg output on line {line_number}")
            package_name, version, architecture, raw_status = parts
            if ":" in package_name:
                package_name = package_name.rsplit(":", 1)[0]
            status_code = raw_status.strip()
            if status_code == "ii":
                state = "installed"
            elif status_code[:1] == "i":
                state = "partially_installed"
            else:
                state = "not_installed"
        else:
            parts = line.split("\t")
            if len(parts) != 3 or not all(parts):
                raise ValueError(f"unexpected rpm output on line {line_number}")
            package_name, version, architecture = parts
            state = "installed"

        packages.append({
            "name": package_name,
            "version": version,
            "ecosystem": ecosystem,
            "architecture": architecture,
            "state": state,
            "source_manager": name,
        })
    packages.sort(
        key=lambda item: (
            item["ecosystem"], item["name"], item["architecture"] or "",
            item["version"], item["state"]
        )
    )
    return {
        "packages": packages,
        "complete": True,
        "source": {"manager": name, "read_only": True},
    }


def verify(inventory: dict[str, Any], baseline: dict[str, Any]) -> dict[str, Any]:
    packages = inventory.get("packages")
    expectations = baseline.get("expectations")
    if not isinstance(packages, list) or not isinstance(expectations, list):
        raise ValueError("packages and expectations must be arrays")

    inventory_complete = inventory.get("complete", False)
    if not isinstance(inventory_complete, bool):
        raise ValueError("inventory.complete must be a boolean when supplied")

    installed: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for index, package in enumerate(packages):
        if not isinstance(package, dict) or not all(
            isinstance(package.get(key), str) and package[key]
            for key in ("name", "version", "ecosystem")
        ):
            raise ValueError(f"packages[{index}] requires name/version/ecosystem")
        state = package.get("state", "unknown")
        if not isinstance(state, str) or state not in PACKAGE_STATES:
            raise ValueError(f"packages[{index}].state is invalid")
        architecture = package.get("architecture")
        if architecture is not None and (not isinstance(architecture, str) or not architecture):
            raise ValueError(f"packages[{index}].architecture must be non-empty text when supplied")
        record = {
            "version": package["version"],
            "state": state,
            "architecture": architecture,
        }
        key = (package["ecosystem"].casefold(), package["name"])
        installed.setdefault(key, []).append(record)

    results = []
    seen_expectations = set()
    for index, expectation in enumerate(expectations):
        if not isinstance(expectation, dict):
            raise ValueError(f"expectations[{index}] must be an object")
        if not all(
            isinstance(expectation.get(key), str) and expectation[key]
            for key in ("name", "ecosystem")
        ):
            raise ValueError(f"expectations[{index}] malformed")

        name = expectation["name"]
        ecosystem = expectation["ecosystem"]
        key = (ecosystem.casefold(), name)
        if key in seen_expectations:
            raise ValueError(f"duplicate package expectation: {key[0]}:{key[1]}")
        seen_expectations.add(key)

        expected_state = expectation.get("expected_state", "installed")
        if not isinstance(expected_state, str) or expected_state not in {"installed", "absent"}:
            raise ValueError(f"expectations[{index}].expected_state must be installed or absent")
        expected_version = expectation.get("expected_version")
        if expected_state == "installed":
            if not isinstance(expected_version, str) or not expected_version:
                raise ValueError(f"expectations[{index}] requires expected_version for installed packages")
        elif expected_version is not None and (
            not isinstance(expected_version, str) or not expected_version
        ):
            raise ValueError(f"expectations[{index}].expected_version must be non-empty text when supplied")

        expected_architecture = expectation.get("architecture")
        if expected_architecture is not None and (
            not isinstance(expected_architecture, str) or not expected_architecture
        ):
            raise ValueError(f"expectations[{index}].architecture must be non-empty text")

        observed_all = installed.get(key, [])
        selected = [
            item for item in observed_all
            if expected_architecture is None or item["architecture"] == expected_architecture
        ]
        installed_records = [item for item in selected if item["state"] == "installed"]
        present_records = [
            item for item in selected
            if item["state"] in {"installed", "partially_installed"}
        ]
        observed = [
            {
                "version": item["version"],
                "architecture": item["architecture"],
                "state": item["state"],
            }
            for item in selected
        ]
        scheme = None
        comparison = "not_applicable"
        matched_version = None
        reasons: list[str] = []

        unknown_state_records = [item for item in selected if item["state"] == "unknown"]
        if expected_state == "absent":
            if present_records:
                status = "differs_from_expected"
                reasons.append("package_record_present")
            elif unknown_state_records:
                status = "inconclusive"
                reasons.append("package_state_unknown")
            elif inventory_complete:
                status = "matches_expected"
            else:
                status = "inconclusive"
                reasons.append("absence_not_verified_by_complete_inventory")
        elif not selected:
            if inventory_complete and expected_architecture is None:
                status = "differs_from_expected"
                reasons.append("package_not_observed_in_complete_inventory")
            else:
                status = "inconclusive"
                reasons.append("package_or_requested_architecture_not_observed")
        elif not installed_records:
            if unknown_state_records:
                status = "inconclusive"
                reasons.append("package_state_unknown")
            else:
                status = "differs_from_expected"
                reasons.append("package_not_fully_installed")
        else:
            try:
                scheme = _scheme_for(ecosystem, expectation.get("version_scheme"))
                comparisons = [
                    (item, compare_versions(item["version"], expected_version, scheme))
                    for item in installed_records
                ]
            except ComparisonUnavailable as exc:
                comparisons = []
                status = "inconclusive"
                comparison = "unavailable"
                reasons.append(str(exc))
            else:
                comparison = scheme
                if comparisons and all(result == 0 for _, result in comparisons):
                    status = "matches_expected"
                    matched_version = expected_version
                else:
                    status = "differs_from_expected"
                    if scheme == "exact":
                        reasons.append("one_or_more_installed_instances_differ_from_expected")
                    else:
                        reasons.append("one_or_more_installed_instances_differ_under_native_version_ordering")

        results.append({
            "name": name,
            "ecosystem": ecosystem,
            "expected_state": expected_state,
            "expected_version": expected_version,
            "expected_architecture": expected_architecture,
            "observed_packages": observed,
            "status": status,
            "comparison": comparison,
            "matched_version": matched_version,
            "reasons": reasons,
            "limitations": [
                "Package database state does not prove that running processes use the installed files.",
                "Configuration, service health, loaded modules and runtime reachability are not verified.",
                "A missing observation is inconclusive; it is not proof that software is absent or safe.",
            ],
        })

    results.sort(key=lambda item: (item["ecosystem"], item["name"], item["expected_architecture"] or ""))
    return {
        "schema_version": "1.1",
        "mode": "read_only_native_package_baseline_verification",
        "system_mutation": False,
        "summary": {
            "matches_expected": sum(item["status"] == "matches_expected" for item in results),
            "differs_from_expected": sum(item["status"] == "differs_from_expected" for item in results),
            "inconclusive": sum(item["status"] == "inconclusive" for item in results),
        },
        "results": results,
    }


def _validate_output_path(args: argparse.Namespace) -> None:
    if not args.out:
        return
    paths = [Path(args.baseline).resolve()]
    if args.inventory:
        paths.append(Path(args.inventory).resolve())
    if Path(args.out).resolve() in paths:
        raise ValueError("--out must not overwrite an input file")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory")
    parser.add_argument("--system", action="store_true", help="collect local Linux package inventory read-only")
    parser.add_argument("--manager", choices=["auto", "dpkg", "rpm", "pacman"], default="auto")
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--out")
    args = parser.parse_args()
    try:
        _validate_output_path(args)
        if args.system == bool(args.inventory):
            raise ValueError("provide exactly one of --system or --inventory")
        inventory = (
            collect_system_inventory(args.manager)
            if args.system
            else load(args.inventory)
        )
        result = verify(inventory, load(args.baseline))
        output = json.dumps(result, indent=2, sort_keys=True) + "\n"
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
