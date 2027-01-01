"""Write the software bill of materials (CycloneDX 1.5) of the tested set of packages.

    python scripts/build_sbom.py            write docs/enterprise/SBOM.cdx.json
    python scripts/build_sbom.py --check    fail when the file does not match requirements-tested.txt

Licences come from the metadata of the installed packages. Run it in the environment that the tests use.
"""
from __future__ import annotations

import json
import re
import sys
from importlib import metadata
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "docs" / "enterprise" / "SBOM.cdx.json"
_PIN = re.compile(r"^([A-Za-z0-9._-]+)==([^\s;]+)$")


def _name(text: str) -> str:
    return re.sub(r"[-_.]+", "-", text).lower()


def pinned(text: str) -> dict[str, str]:
    """The packages and versions in a requirements file. A line that is not an exact version is an error."""
    found = {}
    for line in text.splitlines():
        line = line.split("#")[0].strip()
        if not line:
            continue
        match = _PIN.match(line)
        if not match:
            raise ValueError(f"Not an exact version: {line}")
        found[_name(match[1])] = match[2]
    return found


def _licence(name: str) -> str:
    """The licence that the installed package names, or an empty string."""
    try:
        details = metadata.metadata(name)
    except metadata.PackageNotFoundError:
        return ""
    classifiers = [line.rsplit(" :: ", 1)[-1] for line in details.get_all("Classifier") or [] if line.startswith("License :: ")]
    text = details.get("License-Expression") or "; ".join(classifiers) or (details.get("License") or "").strip()
    return text.splitlines()[0][:120] if text else ""


def build(packages: dict[str, str], direct: set[str]) -> dict[str, Any]:
    components = []
    for name, version in sorted(packages.items()):
        purl, licence = f"pkg:pypi/{name}@{version}", _licence(name)
        components.append({
            "type": "library", "bom-ref": purl, "name": name, "version": version, "purl": purl,
            "scope": "required",
            "licenses": [{"license": {"name": licence}}] if licence else [],
            "properties": [{"name": "shoir:asked-for-directly", "value": str(name in direct).lower()}],
        })
    return {
        "bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
        "metadata": {
            "component": {"type": "application", "bom-ref": "shoir-ie", "name": "shoir-ie"},
            "properties": [{"name": "shoir:source", "value": "requirements-tested.txt, the set that the tests ran with. "
                            "The live app installs requirements.txt, which is not pinned, so it can differ."}],
        },
        "components": components,
    }


def current() -> dict[str, Any]:
    direct = {
        _name(re.split(r"[\s\[<>=!~;]", line, maxsplit=1)[0])
        for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    }
    return build(pinned((ROOT / "requirements-tested.txt").read_text(encoding="utf-8")), direct)


def differences(document: dict[str, Any], packages: dict[str, str]) -> list[str]:
    listed = {part["name"]: part["version"] for part in document["components"]}
    return sorted(
        f"{name}: {listed.get(name, 'not listed')} in the SBOM, {packages.get(name, 'not used')} in requirements-tested.txt"
        for name in listed.keys() | packages.keys() if listed.get(name) != packages.get(name)
    )


if __name__ == "__main__":
    if "--check" in sys.argv:
        found = differences(json.loads(TARGET.read_text(encoding="utf-8")),
                            pinned((ROOT / "requirements-tested.txt").read_text(encoding="utf-8")))
        print("\n".join(found) or "The SBOM matches requirements-tested.txt.")
        sys.exit(bool(found))
    TARGET.write_text(json.dumps(current(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {TARGET.relative_to(ROOT)}")
