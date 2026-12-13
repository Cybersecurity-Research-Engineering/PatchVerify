# PatchVerify

Read-only Linux package baseline verification.

## Quick start: supplied inventory

Requires Python 3.11+.

```bash
python -m pip install .
patch-verify --inventory inventory.json --baseline baseline.json
```

Inventory:

```json
{"packages":[{"name":"openssl","version":"3.0.1-1","ecosystem":"deb"}]}
```

Baseline:

```json
{"expectations":[{"name":"openssl","ecosystem":"deb","expected_version":"3.0.1-1"}]}
```

Statuses are `matches_expected`, `differs_from_expected`, and `inconclusive`. Comparisons are exact version strings.

## Quick start: live local package inventory

PatchVerify can query the local package database without changing the system:

```bash
patch-verify --system --manager dpkg --baseline baseline.json
patch-verify --system --manager rpm --baseline baseline.json
patch-verify --system --manager pacman --baseline baseline.json
```

Use `--manager auto` only when exactly one supported package manager is detected. If multiple managers are installed, PatchVerify refuses to guess. Commands are invoked as fixed argument arrays with no shell, a 30-second timeout, and no root requirement. The inventory source is recorded in the returned data.

## Safety and limitations

- Inventory queries are read-only. PatchVerify never installs, removes, upgrades, or changes packages or services.
- The system collector supports Linux dpkg, RPM and pacman databases.
- Version comparison is exact-string only. Vendor backports, epochs, distro-specific version ordering, running-process state and configuration state are not evaluated.
- A missing package observation is reported as inconclusive, not safe.
- Inputs are bounded to 2 MB; duplicate JSON keys and invalid UTF-8 are rejected.
- The CI pipeline performs a read-only dpkg inventory smoke test on Ubuntu.

## Development

```bash
python -m pip install -e . pytest
pytest -q
```

CI covers Python 3.11–3.13. Not production-ready.
