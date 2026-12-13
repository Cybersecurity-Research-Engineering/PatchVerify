import pytest
from patchverify.cli import verify

def test_exact_version_states():
 r=verify({"packages":[{"name":"openssl","version":"3.0.1","ecosystem":"deb"}]},{"expectations":[{"name":"openssl","ecosystem":"deb","expected_version":"3.0.1"},{"name":"curl","ecosystem":"deb","expected_version":"1"}]})
 assert {x["name"]: x["status"] for x in r["results"]} == {"openssl": "matches_expected", "curl": "inconclusive"}
 assert r["system_mutation"] is False

def test_mismatch_is_not_auto_remediated():
 r=verify({"packages":[{"name":"x","version":"2","ecosystem":"rpm"}]},{"expectations":[{"name":"x","ecosystem":"rpm","expected_version":"1"}]})
 assert r["results"][0]["status"]=="differs_from_expected"

def test_reject_bad_inventory():
 with pytest.raises(ValueError):verify({"packages":[{}]},{"expectations":[]})


def test_rejects_duplicate_baseline_expectations():
    expected = {"name": "x", "ecosystem": "deb", "expected_version": "1"}
    with pytest.raises(ValueError):
        verify({"packages": []}, {"expectations": [expected, expected]})

def test_output_is_sorted_deterministically():
    inventory = {"packages": []}
    a = {"name": "z", "ecosystem": "deb", "expected_version": "1"}
    b = {"name": "a", "ecosystem": "deb", "expected_version": "1"}
    result = verify(inventory, {"expectations": [a, b]})
    assert [item["name"] for item in result["results"]] == ["a", "z"]

def test_dpkg_inventory_parser_is_read_only(monkeypatch):
    import subprocess
    from patchverify.cli import collect_system_inventory
    monkeypatch.setattr("patchverify.cli.platform.system", lambda: "Linux")
    monkeypatch.setattr("patchverify.cli.shutil.which", lambda command: "/usr/bin/dpkg-query" if command == "dpkg-query" else None)
    def fake_run(command, **kwargs):
        assert command[0] == "/usr/bin/dpkg-query"
        assert kwargs["shell"] is False
        assert kwargs["check"] is True
        return subprocess.CompletedProcess(command, 0, "openssl:amd64\\t3.0.1-1\\tamd64\\n", "")
    monkeypatch.setattr("patchverify.cli.subprocess.run", fake_run)
    result = collect_system_inventory("dpkg")
    assert result["source"]["read_only"] is True
    assert result["packages"][0]["name"] == "openssl"
    assert result["packages"][0]["version"] == "3.0.1-1"
    assert result["packages"][0]["ecosystem"] == "deb"

def test_auto_manager_rejects_ambiguous_host(monkeypatch):
    from patchverify.cli import collect_system_inventory
    monkeypatch.setattr("patchverify.cli.platform.system", lambda: "Linux")
    monkeypatch.setattr("patchverify.cli.shutil.which", lambda command: "/usr/bin/" + command)
    with pytest.raises(ValueError, match="multiple package managers"):
        collect_system_inventory("auto")

def test_system_inventory_rejects_non_linux(monkeypatch):
    from patchverify.cli import collect_system_inventory
    monkeypatch.setattr("patchverify.cli.platform.system", lambda: "Windows")
    with pytest.raises(ValueError, match="only on Linux"):
        collect_system_inventory("dpkg")
