# PatchVerify

Read-only package baseline verification for Linux asset-management workflows.

## Quick start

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

Statuses are `matches_expected`, `differs_from_expected`, and `inconclusive`. This first version accepts a supplied inventory file; it does not yet query dpkg, RPM or pacman.

## Safety and limitations

No package manager is invoked and no files, packages, services or system configuration are modified. Comparisons are exact strings. Vendor backports, distro epochs/revisions, running-process state and configuration state are not evaluated. Inputs are bounded to 2 MB; duplicate keys and invalid UTF-8 are rejected.

## Development

```bash
python -m pip install -e . pytest
pytest -q
```

CI covers Python 3.11–3.13. Not production-ready.
