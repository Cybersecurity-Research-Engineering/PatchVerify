import subprocess

import pytest

from patchverify.cli import collect_system_inventory, verify


def test_exact_version_states():
    result = verify(
        {"packages": [{"name": "openssl", "version": "3.0.1", "ecosystem": "deb"}]},
        {
            "expectations": [
                {"name": "openssl", "ecosystem": "deb", "expected_version": "3.0.1"},
                {"name": "curl", "ecosystem": "deb", "expected_version": "1"},
            ]
        },
    )
    assert {item["name"]: item["status"] for item in result["results"]} == {
        "openssl": "matches_expected",
        "curl": "inconclusive",
    }
    assert result["system_mutation"] is False


def test_mismatch_is_not_auto_remediated():
    result = verify(
        {"packages": [{"name": "x", "version": "2", "ecosystem": "rpm"}]},
        {"expectations": [{"name": "x", "ecosystem": "rpm", "expected_version": "1"}]},
    )
    assert result["results"][0]["status"] == "differs_from_expected"


def test_reject_bad_inventory():
    with pytest.raises(ValueError):
        verify({"packages": [{}]}, {"expectations": []})


def test_rejects_duplicate_baseline_expectations():
    expected = {"name": "x", "ecosystem": "deb", "expected_version": "1"}
    with pytest.raises(ValueError):
        verify({"packages": []}, {"expectations": [expected, expected]})


def test_output_is_sorted_deterministically():
    inventory = {"packages": []}
    first = {"name": "z", "ecosystem": "deb", "expected_version": "1"}
    second = {"name": "a", "ecosystem": "deb", "expected_version": "1"}
    result = verify(inventory, {"expectations": [first, second]})
    assert [item["name"] for item in result["results"]] == ["a", "z"]


def test_dpkg_inventory_parser_is_read_only(monkeypatch):
    monkeypatch.setattr("patchverify.cli.platform.system", lambda: "Linux")
    monkeypatch.setattr(
        "patchverify.cli.shutil.which",
        lambda command: "/usr/bin/dpkg-query" if command == "dpkg-query" else None,
    )

    def fake_run(command, **kwargs):
        assert command == [
            "/usr/bin/dpkg-query",
            "-W",
            "-f=${binary:Package}\t${Version}\t${Architecture}\n",
        ]
        assert kwargs["shell"] is False
        assert kwargs["check"] is True
        return subprocess.CompletedProcess(
            command, 0, "openssl:amd64\t3.0.1-1\tamd64\n", ""
        )

    monkeypatch.setattr("patchverify.cli.subprocess.run", fake_run)
    result = collect_system_inventory("dpkg")
    assert result["source"]["read_only"] is True
    assert result["packages"][0]["name"] == "openssl"
    assert result["packages"][0]["version"] == "3.0.1-1"
    assert result["packages"][0]["ecosystem"] == "deb"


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
    assert result["source"] == {"manager": "pacman", "read_only": True}
    assert result["packages"] == [
        {
            "name": "firefox",
            "version": "134.0-1",
            "ecosystem": "arch",
            "architecture": None,
            "source_manager": "pacman",
        },
        {
            "name": "linux",
            "version": "6.12.1.arch1-1",
            "ecosystem": "arch",
            "architecture": None,
            "source_manager": "pacman",
        },
    ]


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
