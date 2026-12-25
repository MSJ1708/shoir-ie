"""Write docs/enterprise/MODULE_REGISTRY_AND_ENTITLEMENT_MATRIX.csv from the rules the app uses.

    PYTHONPATH=. python scripts/build_module_register.py

tests/test_module_register.py fails when the file and the code differ.
"""
from __future__ import annotations

import ast
import csv
import io
from pathlib import Path

from industrial_platform import PLATFORM_CATALOG
from shoir_tier_capabilities import BASE_TIERS, MODULE_REQUIREMENTS, RESEARCH_PACK, tier_allows
from shoir_tool_registry import TOOL_TARGETS, tier_opens_tool, tool_app_module, tool_required_plan

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "enterprise" / "MODULE_REGISTRY_AND_ENTITLEMENT_MATRIX.csv"
PLANS = (*BASE_TIERS, *(f"{base} + {RESEARCH_PACK}" for base in BASE_TIERS))
# A module that needs something made in another module, whatever the plan.
NEEDS = {"Evidence Degradation Lab": "A saved study from Experiment Lab (Enterprise)"}
STATES = {
    "IMPLEMENTED_NEEDS_VALIDATION": "Implemented; not validated on site",
    "FOUNDATION_ONLY": "Not implemented; see remaining gap",
    "EXTERNAL_CONFIGURATION_REQUIRED": "Needs an outside service",
}

# Annex I2. A person could be hurt if someone acts on a wrong result of these. No module sends a command to a machine.
SAFETY_RELEVANT = {
    "AGV Fleet Dispatcher", "Fully Automated Emergency Response & Humanitarian Disaster Logistics System",
    "Human Factors & Ergonomics (NIOSH)", "IoT Digital Twin", "Live Industrial Digital Twin", "Predictive Maintenance Digital Twin",
    "Predictive Maintenance Hub", "Quality Control, Six Sigma & Reliability", "Quality Engineering & Reliability",
    "🔌 Edge-Connected IoT Digital Twin Bridge", "FMEA Manager", "Weibull Reliability Analyzer", "Preventive Maintenance Planner",
    "Reliability-Centered Maintenance Assistant", "Ergonomics Assessment Toolkit", "Job Safety and Hazard Register",
    "Maintenance Backlog Optimizer", "Safety Incident Trend Analyzer",
}


def criticality(name: str) -> str:
    return "Safety-relevant advice" if name in SAFETY_RELEVANT else "Advice"


def catalogue_categories() -> dict[str, str]:
    """Categories of app modules, read from the MODULE_CATALOG literal in app.py without starting the app."""
    found: dict[str, str] = {}
    for node in ast.walk(ast.parse((ROOT / "app.py").read_text(encoding="utf-8"))):
        if isinstance(node, ast.Dict):
            values = {
                key.value: value.value for key, value in zip(node.keys, node.values)
                if isinstance(key, ast.Constant) and isinstance(value, ast.Constant)
            }
            if {"tier", "category", "name"} <= set(values):
                found[str(values["name"])] = str(values["category"])
    found.update({str(item["name"]): str(item.get("category", "")) for item in PLATFORM_CATALOG})
    return found


def rows() -> list[dict[str, str]]:
    categories, result = catalogue_categories(), []
    for number, (name, plan) in enumerate(sorted(MODULE_REQUIREMENTS.items()), start=1):
        result.append({
            "id": f"M{number:03d}", "kind": "App module", "name": name, "category": categories.get(name, ""),
            "minimum_plan": plan, "opens_in": "Main menu", "state": "Implemented; not validated on site",
            "criticality": criticality(name), "needs": NEEDS.get(name, ""), "remaining_gap": "",
            **{f"opens with {label}": "yes" if tier_allows(label, plan) else "no" for label in PLANS},
        })
    for tool in TOOL_TARGETS:
        tool_id = str(tool["tool_id"])
        module = tool_app_module(tool_id)
        result.append({
            "id": tool_id, "kind": "Workbench tool", "name": str(tool["canonical_name"]), "category": str(tool["workbench"]),
            "minimum_plan": tool_required_plan(tool_id), "opens_in": module or str(tool["existing_module_or_route"]),
            "state": STATES[str(tool["implementation_status"])], "criticality": criticality(str(tool["canonical_name"])), "needs": "",
            "remaining_gap": str(tool["remaining_gap"]),
            **{f"opens with {label}": "yes" if tier_opens_tool(label, tool_id) else "no" for label in PLANS},
        })
    return result


def as_csv() -> str:
    table, stream = rows(), io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=list(table[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(table)
    return stream.getvalue()


if __name__ == "__main__":
    OUTPUT.write_text(as_csv(), encoding="utf-8")
    print(f"{OUTPUT.relative_to(ROOT)}: {len(rows())} rows")
