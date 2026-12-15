import subprocess

import pytest

from patchverify.cli import (
    collect_system_inventory,
    compare_arch_versions,
    compare_debian_versions,
    compare_rpm_versions,
    verify,
)


def _pkg(name, version, ecosystem, architecture=None, state="installed"):
    return {
        "name": name,
        "version": version,
        "ecosystem": ecosystem,
        "architecture": architecture,
        "state": state,
    }


def test_native_debian_version_ordering_handles_epoch_tilde_and_revision():
    assert compare_debian_versions("1.0~rc1-1", "1.0-1") < 0
    assert compare_debian_versions("1:0.1-1", "99.0-1") > 0
    assert compare_debian_versions("1.0-2", "1.0-10") < 0
    assert compare_debian_versions("1.0-1", "1.0-1") == 0


def test_native_rpm_version_ordering_handles_epoch_tilde_and_release():
    assert compare_rpm_versions("1.0~rc1-1.el9", "1.0-1.el9") < 0
    assert compare_rpm_versions("1:0.1-1.el9", "99.0-1.el9") > 0
    assert compare_rpm_versions("1.0-1.el9", "1.0-2.el9") < 0
    assert compare_rpm_versions("1.0-1.el9", "1.0-1.el9") == 0


def test_native_arch_ordering_handles_epoch_and_pkgrel():
    assert compare_arch_versions("1.0-1", "1.0-2") < 0
    assert compare_arch_versions("1:0.1-1", "99.0-1") > 0
    assert compare_arch_versions("1.0", "1.0-9") == 0


def test_native_version_match_works_for_all_three_linux_ecosystems():
    result = verify(
        {
            "complete": True,
            "packages": [
                _pkg("openssl", "1:3.0.7-27.el9", "rpm", "x86_64"),
                _pkg("libc6", "2.36-9+deb12u4", "deb", "amd64"),
                _pkg("linux", "6.12.1.arch1-1", "arch"),
            ],
        },
        {
            "expectations": [
                {"name": "openssl", "ecosystem": "rpm", "expected_version": "1:3.0.7-27.el9"},
                {"name": "libc6", "ecosystem": "deb", "expected_version": "2.36-9+deb12u4"},
                {"name": "linux", "ecosystem": "arch", "expected_version": "6.12.1.arch1-1"},
            ]
        },
    )
    assert [item["status"] for item in result["results"]] == [
        "matches_expected", "matches_expected", "matches_expected"
    ]
    assert result["summary"]["matches_expected"] == 3
    assert {item["comparison"] for item in result["results"]} == {"debian", "rpm", "arch"}


def test_native_version_difference_is_reported():
    result = verify(
        {"complete": True, "packages": [_pkg("openssl", "1:3.0.7-27.el9", "rpm", "x86_64")]},
        {
            "expectations": [
                {"name": "openssl", "ecosystem": "rpm", "expected_version": "2:3.0.1-1.el9"}
            ]
        },
    )
    assert result["results"][0]["status"] == "differs_from_expected"
    assert result["results"][0]["comparison"] == "rpm"


def test_unknown_ecosystem_is_inconclusive_unless_exact_scheme_is_explicit():
    unsupported = verify(
        {"complete": True, "packages": [_pkg("library", "1.0", "Maven")]},
        {"expectations": [{"name": "library", "ecosystem": "Maven", "expected_version": "1.0"}]},
    )
    exact = verify(
        {"complete": True, "packages": [_pkg("library", "1.0", "Maven")]},
        {
            "expectations": [
                {
                    "name": "library",
                    "ecosystem": "Maven",
                    "expected_version": "1.0",
                    "version_scheme": "exact",
                }
            ]
        },
    )
    assert unsupported["results"][0]["status"] == "inconclusive"
    assert exact["results"][0]["status"] == "matches_expected"


def test_package_state_must_be_confirmed_before_version_match():
    result = verify(
        {"complete": True, "packages": [_pkg("openssl", "3.0.1", "deb", "amd64", state="unknown")]},
        {"expectations": [{"name": "openssl", "ecosystem": "deb", "expected_version": "3.0.1"}]},
    )
    assert result["results"][0]["status"] == "inconclusive"
    assert "package_state_unknown" in result["results"][0]["reasons"]


def test_partially_installed_package_does_not_pass_installed_baseline():
    result = verify(
        {
            "complete": True,
            "packages": [_pkg("openssl", "3.0.1", "deb", "amd64", state="partially_installed")],
        },
        {"expectations": [{"name": "openssl", "ecosystem": "deb", "expected_version": "3.0.1"}]},
    )
    assert result["results"][0]["status"] == "differs_from_expected"
    assert "package_not_fully_installed" in result["results"][0]["reasons"]


def test_expected_absence_requires_a_complete_inventory():
    incomplete = verify(
        {"packages": []},
        {"expectations": [{"name": "extra", "ecosystem": "deb", "expected_state": "absent"}]},
    )
    complete = verify(
        {"complete": True, "packages": []},
        {"expectations": [{"name": "extra", "ecosystem": "deb", "expected_state": "absent"}]},
    )
    assert incomplete["results"][0]["status"] == "inconclusive"
    assert complete["results"][0]["status"] == "matches_expected"


def test_present_package_fails_expected_absence():
    result = verify(
        {"complete": True, "packages": [_pkg("extra", "1.0", "deb", state="installed")]},
        {"expectations": [{"name": "extra", "ecosystem": "deb", "expected_state": "absent"}]},
    )
    assert result["results"][0]["status"] == "differs_from_expected"


def test_dpkg_non_installed_record_can_confirm_absence():
    result = verify(
        {"complete": True, "packages": [_pkg("old", "1.0", "deb", state="not_installed")]},
        {"expectations": [{"name": "old", "ecosystem": "deb", "expected_state": "absent"}]},
    )
    assert result["results"][0]["status"] == "matches_expected"


def test_architecture_specific_baseline_uses_matching_architecture():
    result = verify(
        {
            "complete": True,
            "packages": [
                _pkg("libc", "2.39-1", "arch", "x86_64"),
                _pkg("libc", "2.39-1", "arch", "aarch64"),
            ],
        },
        {
            "expectations": [
                {
                    "name": "libc",
                    "ecosystem": "arch",
                    "expected_version": "2.39-1",
                    "architecture": "aarch64",
                }
            ]
        },
    )
    assert result["results"][0]["status"] == "matches_expected"
    assert result["results"][0]["observed_packages"][0]["architecture"] == "aarch64"


def test_missing_requested_architecture_is_inconclusive():
    result = verify(
        {"complete": True, "packages": [_pkg("libc", "2.39-1", "arch", "x86_64")]},
        {
            "expectations": [
                {
                    "name": "libc",
                    "ecosystem": "arch",
                    "expected_version": "2.39-1",
                    "architecture": "aarch64",
                }
            ]
        },
    )
    assert result["results"][0]["status"] == "inconclusive"


def test_rejects_malformed_inventory_and_expectations():
    with pytest.raises(ValueError):
        verify({"packages": [{}]}, {"expectations": []})
    with pytest.raises(ValueError):
        verify({"packages": []}, {"expectations": [{"name": "x"}]})


def test_duplicate_baseline_expectations_are_rejected():
    expected = {"name": "x", "ecosystem": "deb", "expected_version": "1"}
    with pytest.raises(ValueError, match="duplicate package expectation"):
        verify({"packages": []}, {"expectations": [expected, expected]})


def test_invalid_inventory_complete_flag_is_rejected():
    with pytest.raises(ValueError, match="inventory.complete"):
        verify({"complete": "yes", "packages": []}, {"expectations": []})


def test_invalid_package_state_is_rejected():
    with pytest.raises(ValueError, match="state is invalid"):
        verify({"packages": [_pkg("x", "1", "deb", state=[])]}, {"expectations": []})


def test_output_is_sorted_deterministically():
    inventory = {"complete": True, "packages": []}
    first = {"name": "z", "ecosystem": "deb", "expected_state": "absent"}
    second = {"name": "a", "ecosystem": "deb", "expected_state": "absent"}
    result = verify(inventory, {"expectations": [first, second]})
    assert [item["name"] for item in result["results"]] == ["a", "z"]


def test_dpkg_inventory_parser_reports_installed_state_and_is_read_only(monkeypatch):
    monkeypatch.setattr("patchverify.cli.platform.system", lambda: "Linux")
    monkeypatch.setattr(
        "patchverify.cli.shutil.which",
        lambda command: "/usr/bin/dpkg-query" if command == "dpkg-query" else None,
    )

    def fake_run(command, **kwargs):
        assert command == [
            "/usr/bin/dpkg-query",
            "-W",
            "-f=" + chr(36) + "{binary:Package}\t" + chr(36) + "{Version}\t"
            + chr(36) + "{Architecture}\t" + chr(36) + "{db:Status-Abbrev}\n",
        ]
        assert kwargs["shell"] is False
        assert kwargs["check"] is True
        assert kwargs["timeout"] == 30
        return subprocess.CompletedProcess(
            command, 0, "openssl:amd64\t3.0.1-1\tamd64\tii \n", ""
        )

    monkeypatch.setattr("patchverify.cli.subprocess.run", fake_run)
    result = collect_system_inventory("dpkg")
    assert result["source"] == {"manager": "dpkg", "read_only": True}
    assert result["complete"] is True
    assert result["packages"][0]["name"] == "openssl"
    assert result["packages"][0]["version"] == "3.0.1-1"
    assert result["packages"][0]["ecosystem"] == "deb"
    assert result["packages"][0]["state"] == "installed"


def test_dpkg_non_installed_state_is_not_reported_as_installed(monkeypatch):
    monkeypatch.setattr("patchverify.cli.platform.system", lambda: "Linux")
    monkeypatch.setattr(
        "patchverify.cli.shutil.which",
        lambda command: "/usr/bin/dpkg-query" if command == "dpkg-query" else None,
    )
    monkeypatch.setattr(
        "patchverify.cli.subprocess.run",
        lambda command, **kwargs: subprocess.CompletedProcess(
            command, 0, "old-package\t1.0\tamd64\trc \n", ""
        ),
    )
    result = collect_system_inventory("dpkg")
    assert result["packages"][0]["state"] == "not_installed"


def test_rpm_inventory_includes_epoch_release_architecture_and_installed_state(monkeypatch):
    monkeypatch.setattr("patchverify.cli.platform.system", lambda: "Linux")
    monkeypatch.setattr(
        "patchverify.cli.shutil.which",
        lambda command: "/usr/bin/rpm" if command == "rpm" else None,
    )

    def fake_run(command, **kwargs):
        assert command == [
            "/usr/bin/rpm",
            "-qa",
            "--qf",
            "%{NAME}\t%{EPOCHNUM}:%{VERSION}-%{RELEASE}\t%{ARCH}\n",
        ]
        return subprocess.CompletedProcess(
            command, 0, "openssl\t1:3.0.7-27.el9\tx86_64\n", ""
        )

    monkeypatch.setattr("patchverify.cli.subprocess.run", fake_run)
    result = collect_system_inventory("rpm")
    assert result["complete"] is True
    assert result["packages"][0] == {
        "name": "openssl",
        "version": "1:3.0.7-27.el9",
        "ecosystem": "rpm",
        "architecture": "x86_64",
        "state": "installed",
        "source_manager": "rpm",
    }


def test_pacman_inventory_parser_is_read_only(monkeypatch):
    monkeypatch.setattr("patchverify.cli.platform.system", lambda: "Linux")
    monkeypatch.setattr(
        "patchverify.cli.shutil.which",
        lambda command: "/usr/bin/pacman" if command == "pacman" else None,
    )

    def fake_run(command, **kwargs):
        assert command == ["/usr/bin/pacman", "-Q"]
        assert kwargs["shell"] is False
        assert kwargs["check"] is True
        assert kwargs["timeout"] == 30
        return subprocess.CompletedProcess(
            command, 0, "linux 6.12.1.arch1-1\nfirefox 134.0-1\n", ""
        )

    monkeypatch.setattr("patchverify.cli.subprocess.run", fake_run)
    result = collect_system_inventory("pacman")
    assert result["complete"] is True
    assert result["source"] == {"manager": "pacman", "read_only": True}
    assert [item["state"] for item in result["packages"]] == ["installed", "installed"]
    assert [item["name"] for item in result["packages"]] == ["firefox", "linux"]


def test_pacman_malformed_output_is_rejected(monkeypatch):
    monkeypatch.setattr("patchverify.cli.platform.system", lambda: "Linux")
    monkeypatch.setattr(
        "patchverify.cli.shutil.which",
        lambda command: "/usr/bin/pacman" if command == "pacman" else None,
    )
    monkeypatch.setattr(
        "patchverify.cli.subprocess.run",
        lambda command, **kwargs: subprocess.CompletedProcess(
            command, 0, "malformed package record with extra fields\n", ""
        ),
    )
    with pytest.raises(ValueError, match="unexpected pacman output"):
        collect_system_inventory("pacman")


def test_unknown_package_manager_is_reported_as_value_error(monkeypatch):
    monkeypatch.setattr("patchverify.cli.platform.system", lambda: "Linux")
    with pytest.raises(ValueError, match="unsupported package manager"):
        collect_system_inventory("brew")


@pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf"), True, "30"])
def test_invalid_timeout_is_rejected(monkeypatch, timeout):
    monkeypatch.setattr("patchverify.cli.platform.system", lambda: "Linux")
    with pytest.raises(ValueError, match="timeout must be a finite positive"):
        collect_system_inventory("pacman", timeout=timeout)


def test_auto_manager_rejects_ambiguous_host(monkeypatch):
    monkeypatch.setattr("patchverify.cli.platform.system", lambda: "Linux")
    monkeypatch.setattr("patchverify.cli.shutil.which", lambda command: "/usr/bin/" + command)
    with pytest.raises(ValueError, match="multiple package managers"):
        collect_system_inventory("auto")


def test_system_inventory_rejects_non_linux(monkeypatch):
    monkeypatch.setattr("patchverify.cli.platform.system", lambda: "Windows")
    with pytest.raises(ValueError, match="only on Linux"):
        collect_system_inventory("dpkg")


def test_all_installed_instances_must_match_expected_version():
    result = verify(
        {
            "complete": True,
            "packages": [
                _pkg("libfoo", "1:2.0-1", "rpm", "x86_64"),
                _pkg("libfoo", "1:1.9-1", "rpm", "aarch64"),
            ],
        },
        {
            "expectations": [
                {
                    "name": "libfoo",
                    "ecosystem": "rpm",
                    "expected_version": "1:2.0-1",
                }
            ]
        },
    )
    assert result["results"][0]["status"] == "differs_from_expected"
    assert "one_or_more_installed_instances_differ_under_native_version_ordering" in result["results"][0]["reasons"]


def test_all_instances_for_requested_architecture_must_match():
    result = verify(
        {
            "complete": True,
            "packages": [
                _pkg("libfoo", "1:2.0-1", "rpm", "x86_64"),
                _pkg("libfoo", "1:1.9-1", "rpm", "x86_64"),
            ],
        },
        {
            "expectations": [
                {
                    "name": "libfoo",
                    "ecosystem": "rpm",
                    "expected_version": "1:2.0-1",
                    "architecture": "x86_64",
                }
            ]
        },
    )
    assert result["results"][0]["status"] == "differs_from_expected"
