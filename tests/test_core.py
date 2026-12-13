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
