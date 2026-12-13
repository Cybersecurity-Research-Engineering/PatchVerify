# PatchVerify

Read-only Linux package inventory and remediation verification.

## Safety contract
- Reads package-manager inventory only.
- Never installs, removes, upgrades, restarts, or edits system configuration.
- Vendor backports and distro version semantics are not inferred without trusted advisory data.

## Status
Initial implementation is being developed on a review branch. Not production-ready.
