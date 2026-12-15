# PatchVerify

Read-only Linux package baseline and package-state verification.

## Quick start: supplied inventory

Requires Python 3.11+.

```bash
python -m pip install .
patch-verify --inventory inventory.json --baseline baseline.json
```

Inventory example:

```json
{
  "complete": true,
  "packages": [
    {
      "name": "openssl",
      "version": "1:3.0.7-27.el9",
      "ecosystem": "rpm",
      "architecture": "x86_64",
      "state": "installed"
    }
  ]
}
```

Baseline:

```json
{
  "expectations": [
    {
      "name": "openssl",
      "ecosystem": "rpm",
      "expected_version": "1:3.0.7-27.el9",
      "architecture": "x86_64",
      "expected_state": "installed"
    }
  ]
}
```

The `complete` flag means the supplied inventory is asserted to be an exhaustive package-database snapshot. It is not inferred from a partial list. For manually supplied input, leave it false or omit it unless the collection process guarantees completeness.

## Quick start: live local package inventory

PatchVerify can query supported local Linux package databases without changing the system:

```bash
patch-verify --system --manager dpkg --baseline baseline.json
patch-verify --system --manager rpm --baseline baseline.json
patch-verify --system --manager pacman --baseline baseline.json
```

Use `--manager auto` only when exactly one supported manager is detected. If multiple package managers are installed, PatchVerify refuses to guess. Commands are fixed argument arrays with no shell, a 30-second timeout by default, and no root requirement. The resulting inventory is marked complete and records its source manager.

The Debian collector obtains dpkg's package version, architecture and database status abbreviation. Records whose desired/status flags are not the fully installed `ii` state are not treated as installed. RPM inventory includes epoch, version, release and architecture. Pacman inventory records packages returned by `pacman -Q` as installed.

## Native version ordering

Version equality is selected by the package ecosystem, not lexicographic string equality.

| Ecosystem | Comparator |
|---|---|
| `deb`, `debian`, `ubuntu`, `raspbian` | Debian version ordering: epoch, upstream version, tilde and Debian revision |
| `rpm`, `rhel`, `red hat`, `rocky linux`, `almalinux`, `fedora` | RPM EVR ordering: epoch, version, release, tilde and caret segments |
| `arch`, `arch linux` | ALPM-style epoch, pkgver and optional pkgrel ordering |
| Other ecosystems | Inconclusive by default; explicit `version_scheme: "exact"` enables literal equality only |

For baseline comparisons, PatchVerify reports `matches_expected` only when the package state is installed and the selected native comparator considers the observed version equal to the expected version. A native version difference reports `differs_from_expected`. An unsupported comparator or unknown package state reports `inconclusive`.

## Package-state expectations

An expectation defaults to `expected_state: "installed"` and requires `expected_version`. It can optionally require a specific `architecture`.

An explicit `expected_state: "absent"` expectation does not require a version. Absence is only reported as `matches_expected` when the input inventory is marked `complete: true` and no installed or partially installed record exists. A partial inventory cannot prove absence and returns `inconclusive`. A package record with unknown state also remains inconclusive.

## Result meanings

- `matches_expected`: every observed installed package instance selected by the expectation matches the expected version under the native comparator.
- `differs_from_expected`: a package is installed at a different native version, a required package is not fully installed, or an unexpected package is present.
- `inconclusive`: the package/architecture was not observed in a partial inventory, package state is unknown, or no safe version comparator is implemented.

These results describe the package database only. They do not prove that running processes use the installed files, that configuration is correct, or that services and loaded modules are healthy.

## Safety and limitations

- Inventory queries are read-only. PatchVerify never installs, removes, upgrades, downgrades, restarts or changes packages or services.
- System collection is supported for Linux dpkg, RPM and pacman databases.
- Vendor backports are interpreted only through the exact distro package version present in the baseline. PatchVerify does not fetch advisories or infer upstream vulnerability status.
- Running-process, kernel-loaded module, configuration-file, service-health and runtime-network state are not verified.
- A missing observation in a partial inventory is inconclusive, not safe.
- Input JSON is bounded to 2 MB. Duplicate keys, invalid UTF-8 and non-standard JSON numeric constants are rejected.
- The CLI refuses to overwrite inventory or baseline input files with `--out`.

## Development

```bash
python -m pip install -e . pytest
pytest -q
```

CI covers Python 3.11–3.13 and performs a read-only dpkg inventory smoke test on Ubuntu. Parser and comparator tests exercise RPM and Arch behavior without changing a host package database. This is an MVP, not a production-readiness or security-effectiveness claim.
