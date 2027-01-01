"""The software bill of materials names exactly the packages that the tests ran with."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("build_sbom", ROOT / "scripts" / "build_sbom.py")
sbom = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sbom)


def test_the_committed_file_matches_the_tested_packages():
    packages = sbom.pinned((ROOT / "requirements-tested.txt").read_text(encoding="utf-8"))
    document = json.loads(sbom.TARGET.read_text(encoding="utf-8"))
    assert sbom.differences(document, packages) == []
    assert document["bomFormat"] == "CycloneDX" and len(document["components"]) == len(packages) > 50


def test_a_changed_an_added_and_a_removed_package_are_found():
    document = sbom.build({"alpha": "1.0", "beta": "2.0"}, {"alpha"})
    assert document["components"][0]["purl"] == "pkg:pypi/alpha@1.0"
    assert sbom.differences(document, {"alpha": "1.1", "gamma": "3.0"}) == [
        "alpha: 1.0 in the SBOM, 1.1 in requirements-tested.txt",
        "beta: 2.0 in the SBOM, not used in requirements-tested.txt",
        "gamma: not listed in the SBOM, 3.0 in requirements-tested.txt",
    ]


def test_a_version_that_is_not_exact_is_refused():
    assert sbom.pinned("# note\nFoo_Bar==1.0  # why\n") == {"foo-bar": "1.0"}
    with pytest.raises(ValueError):
        sbom.pinned("foo>=1.0")
