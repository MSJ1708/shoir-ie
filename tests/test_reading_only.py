"""Nothing in the app writes to another system, and the maps in the documents name things that exist (Annex 12.5, 12.6 and 12.18)."""
from __future__ import annotations

import ast
import csv
import re
from pathlib import Path

ROOT = Path(__file__).parents[1]
DOCS = ROOT / "docs" / "enterprise"
# Calls that change something at the other end of a connection: MQTT, OPC UA, Modbus, S7 and HTTP.
WRITING = {
    "publish", "publish_multiple", "set_value", "set_attribute", "write_attribute", "write_attribute_value", "write_value", "write_values", "write_coil",
    "write_coils", "write_register", "write_registers", "write_area", "db_write", "call_method", "set_values",
}
HTTP = {"post", "put", "patch", "delete", "request"}
HTTP_ALLOWED = {"durable_account_store.py"}  # The app's own account service.


def writing_calls(source: str, name: str = "x.py") -> list[str]:
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            owner = node.func.value.id if isinstance(node.func.value, ast.Name) else ""
            sends = any(word.arg in {"data", "json"} for word in node.keywords) or len(node.args) > 1
            first = node.args[0].value if node.args and isinstance(node.args[0], ast.Constant) else None
            writes = (node.func.attr in {"urlopen", "Request"} and sends) or (node.func.attr == "request" and str(first).upper() in {"POST", "PUT", "PATCH", "DELETE"})
            if (writes and name not in HTTP_ALLOWED) or node.func.attr in WRITING or (node.func.attr in HTTP and owner in {"requests", "httpx", "session", "client"} and name not in HTTP_ALLOWED):
                found.append(f"{name}:{node.lineno} {owner}.{node.func.attr}")
    return found


def test_no_code_writes_to_another_system():
    assert writing_calls("client.publish('plant/setpoint', 5)") and writing_calls("node.set_value(1)") and writing_calls("requests.post(url)")
    assert writing_calls("urllib.request.urlopen(url, data=b'1')") and writing_calls("connection.request('POST', path)") and not writing_calls("connection.request('GET', path)")
    files = [*ROOT.glob("*.py"), *(ROOT / "pages").glob("*.py")]
    assert len(files) > 50
    assert [call for path in files for call in writing_calls(path.read_text(encoding="utf-8"), path.name)] == []


def rows(name: str) -> list[dict[str, str]]:
    with open(DOCS / name, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_the_capability_map_names_real_modules_and_methods():
    modules = {row["id"]: row for row in rows("MODULE_REGISTRY_AND_ENTITLEMENT_MATRIX.csv")}
    methods = {row["method_id"] for row in rows("ENGINEERING_METHODOLOGY_REGISTER.csv")}
    table = rows("CAPABILITY_MAP.csv")
    assert sorted({row["family"][0] for row in table}) == list("ABCDEFG") and len(table) == 87
    for row in table:
        used = [part for part in row["module_ids"].split("; ") if part]
        known = [part for part in row["method_ids"].split("; ") if part]
        assert set(used) <= set(modules) and set(known) <= methods, row
        assert row["modules"] == "; ".join(modules[one]["name"] for one in used), row
        assert not any(modules[one]["state"].startswith("Not implemented") for one in used), row
        assert row["evidence_level"] == ("Not available" if not used else "Method on record" if known else "Tool without a method on record"), row
        assert used or row["gap"], row


def test_the_sector_matrix_claims_no_readiness_and_knows_every_pack():
    from shoir_data_dictionary import PACKS

    text = (DOCS / "WORKBENCH_AND_DATA_LINEAGE.md").read_text(encoding="utf-8").split("## Sector matrix")[1]
    table = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in text.splitlines() if line.startswith("|")][2:]
    assert len(table) == 17
    assert {row[1] for row in table} <= {"Pack in development", "Restricted", "Discovery required", "Not supported"}
    named = {re.sub(r" \(.*", "", row[2]) for row in table} - {"-"}
    assert named == set(PACKS) and all(pack.state == "PROTOTYPE" for pack in PACKS.values())


def test_the_method_list_offers_nothing_that_the_map_calls_missing():
    from shoir_engineering_os import method_library_frame

    methods = method_library_frame().set_index("Method")["Coverage"]
    missing = {row["capability"] for row in rows("CAPABILITY_MAP.csv") if row["evidence_level"] == "Not available"}
    assert {"Make versus buy", "Anthropometric and reach analysis"} <= missing
    assert methods["Make / Buy"] == methods["Anthropometrics"] == "not available"
