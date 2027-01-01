"""Central tier capabilities and Copilot access policy for Shoir-IE."""

from __future__ import annotations

import re
from typing import Iterable, Optional

TIER_ORDER = [
    "Starter",
    "Mid-Tier Pro",
    "Professional",
    "Enterprise",
    "Enterprise Plus",
    "Research Pack",
]

# Shared by the public module explorer so no paid tier silently disappears from filters.
MODULE_EXPLORER_TIERS = ("All capabilities", *TIER_ORDER)

__all__ = [
    "BASE_TIERS",
    "PLAN_LABELS",
    "RESEARCH_PACK",
    "RESEARCH_PACK_LABEL",
    "RESEARCH_PACK_PRICE",
    "TIER_ORDER",
    "plan_at_sign_in",
    "plan_label",
    "plan_parts",
    "plan_price",
    "MODULE_EXPLORER_TIERS",
    "MODULE_REQUIREMENTS",
    "COPILOT_TOOL_REQUIREMENTS",
    "unique_modules",
    "normalize_tier",
    "tier_allows",
    "module_required_tier",
    "available_modules",
    "audit_module_entitlement_coverage",
    "copilot_gate",
    "copilot_capabilities",
]



def unique_modules(modules: Iterable[str]) -> list[str]:
    """Return non-empty module labels once, preserving their first-seen order."""
    seen = set()
    result = []
    for module in modules:
        label = str(module or "").strip()
        if label and label not in seen:
            seen.add(label)
            result.append(label)
    return result


MODULE_REQUIREMENTS = {
    "AI Copilot": "Starter",
    "ShadowShift — Micro-Loss & Recovery Intelligence": "Enterprise",
    "Excel Data Cleaning & Import": "Starter",
    "Industrial Workbook": "Starter",
    "Research AI": "Research Pack",
    "Statistical Hypothesis Testing": "Research Pack",
    "Literature & Citation Matrix": "Research Pack",
    "Advanced Regression Analysis": "Research Pack",
    "Paper-to-Simulation Auto-Engine": "Research Pack",
    "Adversarial AI Peer-Review Swarm": "Research Pack",
    # These are Enterprise Plus-only modules in app.py's tier4_features menu.
    "Advanced Engineering Copilot": "Enterprise Plus",
    "Live Industrial Digital Twin": "Enterprise Plus",
    "Enterprise Security & Governance": "Enterprise Plus",
    "Predictive Maintenance Digital Twin": "Enterprise Plus",
    "Autonomous Global Supply Chain & Resilient Logistics Network": "Enterprise",
    "Zero-Waste Closed-Loop Mega-Factory (Industrial Symbiosis Engine)": "Enterprise",
    "Real-Time Urban Mobility & Smart Infrastructure Grid": "Enterprise",
    "Fully Automated Emergency Response & Humanitarian Disaster Logistics System": "Enterprise",
    "L-SIMS — Local Capability & Dynamic Industrial Readiness Simulator": "Enterprise",
    "Autonomous Kinetic-Digital Twin (AKDT) for Industrial Logistics Resilience": "Enterprise Plus",
    # Mirror the minimum tiers in industrial_platform.PLATFORM_CATALOG. The
    # regression tests compare both sources to prevent silent policy drift.
    "Industrial Operating System": "Enterprise",
    "Global Project & Digital Thread": "Enterprise",
    "Engineering Validation Center": "Starter",
    "Industrial Data Model & Digital Thread": "Mid-Tier Pro",
    "Advanced Planning & Scheduling": "Professional",
    "Quality Engineering & Reliability": "Professional",
    "Capital Investment & Engineering Economics": "Professional",
    "Workforce Engineering": "Professional",
    "Industrial Sustainability & LCA": "Professional",
    "Benchmarking & Engineering Standards": "Professional",
    "Manufacturing Execution System": "Enterprise",
    "Industrial Simulation Lab": "Enterprise",
    "3D Factory Designer": "Enterprise",
    "Industrial Connectivity Hub": "Enterprise",
    "Multi-Objective Optimization": "Enterprise",
    "Robust & Resilient Optimization": "Enterprise",
    "Engineering Model Registry": "Enterprise",
    "Experiment Lab": "Enterprise",
    "Experiment Engine": "Enterprise",
    "Industrial Control Center": "Enterprise",
    "Engineering Decision Center": "Enterprise",
    "Industrial Data Platform": "Enterprise",
    "Advanced ML Demand Forecasting": "Enterprise",
    "Scenario Versioning & Comparison": "Mid-Tier Pro",
    "Team Workspaces & RBAC": "Enterprise",
    "Executive Report Center": "Enterprise",
    "Localization & Multi-Currency": "Mid-Tier Pro",
    "Production Bottleneck & Capacity Recovery Study": "Mid-Tier Pro",
    # Remaining names declared in industrial_platform.TIER_FEATURES.
    "Carbon Accounting": "Mid-Tier Pro",
    "MEIO Matrix": "Mid-Tier Pro",
    "Fleet Routing": "Mid-Tier Pro",
    "Production Planning & Control (PPC)": "Mid-Tier Pro",
    "Monte Carlo Sim": "Enterprise",
    "Sensitivity Analysis": "Enterprise",
    "Digital Twin & Discrete-Event Simulation": "Enterprise",
    # Explicit minimum tier from app.py's subscription feature registry: Starter.
    "MILP Solvers": "Starter",
    "Inventory Playback": "Starter",
    "Core IE Tools": "Starter",
    "Subscriptions": "Starter",
    "Persistence": "Starter",
    "Facility Layout & Warehousing": "Starter",
    "Enterprise Integration & Collaboration": "Starter",
    "Venture Studio": "Starter",
    # Explicit minimum tier from app.py's subscription feature registry: Mid-Tier Pro.
    "IoT Digital Twin": "Mid-Tier Pro",
    "Slotting & Gantt": "Mid-Tier Pro",
    "Warehouse Heatmap": "Mid-Tier Pro",
    "Supplier Risk Matrix": "Mid-Tier Pro",
    "Scenarios": "Mid-Tier Pro",
    "AGV Fleet Dispatcher": "Mid-Tier Pro",
    "Geospatial Network Designer": "Mid-Tier Pro",
    "Lean Manufacturing & Shop Floor Operations": "Mid-Tier Pro",
    "Quality Control, Six Sigma & Reliability": "Mid-Tier Pro",
    "Engineering Economics & Finance": "Mid-Tier Pro",
    # Explicit minimum tier from app.py's subscription feature registry: Enterprise.
    "FastAPI Gateway": "Enterprise",
    "Webhook Alerts": "Enterprise",
    "Agentic Workflows": "Enterprise",
    "Control Tower": "Enterprise",
    "Cryptographic Ledger": "Enterprise",
    "Predictive Maintenance Hub": "Enterprise",
    "Human Factors & Ergonomics (NIOSH)": "Enterprise",
    "Green IE & Sustainability": "Enterprise",
    # Explicit minimum tier from app.py's subscription feature registry: Research Pack.
    "Evidence Degradation & Decision-Readiness Lab": "Research Pack",
    "LaTeX Document Formatter": "Research Pack",
    "Live Reproducible Paper Canvas": "Research Pack",
    "Adversarial Chaos & Shock Injector": "Research Pack",
    "Adversarially Stressed Synthetic Industrial Twins": "Research Pack",
    "Automated Theory-to-Code Formalizer": "Research Pack",
    "Real-Time Quantum-Classical Hybrid Optimization Router": "Research Pack",
    "Automated Code-to-Formal-Proof Verifier": "Research Pack",
    "Decentralized Cryptographic Reproducibility Vault": "Research Pack",
    "Autonomous Parametric Surrogate Swarm": "Research Pack",
    "🔌 Edge-Connected IoT Digital Twin Bridge": "Research Pack",
    "🔌 Universal Cross-Domain Mathematical Isomorphism Engine (UCMIE)": "Research Pack",
    "🔄 Autonomous Epistemic Cross-Disciplinary Falsification Matrix (AE-FRESM)": "Research Pack",
    "Autonomous Cognitive Operations & Zero-Knowledge Mesh (ACO-ZKMS)": "Research Pack",
    "⚡ ACO-ZKMS Master Engine": "Research Pack",
}

COPILOT_TOOL_REQUIREMENTS = {
    "shadowshift": "Enterprise",
    "run milp": "Starter",
    "optimize the network": "Starter",
    "clean workbook": "Starter",
    "format excel": "Starter",
    "format workbook": "Starter",
    "excel cleaning": "Starter",
    "check my tier": "Starter",
    "show my account": "Starter",
    "forecast": "Enterprise",
    "monte carlo": "Enterprise",
    "sensitivity analysis": "Enterprise",
    "agentic workflow": "Enterprise",
    "routing optimization": "Mid-Tier Pro",
    "fleet routing": "Mid-Tier Pro",
    "quality analysis": "Mid-Tier Pro",
    "gage r&r": "Mid-Tier Pro",
    "process capability": "Mid-Tier Pro",
    "unit conversion": "Starter",
    "unit converter": "Starter",
    "currency converter": "Starter",
    "convert units": "Starter",
    "statistical process control": "Mid-Tier Pro",
    "control chart": "Mid-Tier Pro",
    "quality cost": "Mid-Tier Pro",
    "cost of poor quality": "Mid-Tier Pro",
    "mtbf": "Professional",
    "mttr": "Professional",
    "abc xyz inventory": "Mid-Tier Pro",
    "abc/xyz inventory": "Mid-Tier Pro",
    "oee": "Mid-Tier Pro",
    "inventory policy": "Mid-Tier Pro",
    "economic order quantity": "Mid-Tier Pro",
    "reorder point": "Mid-Tier Pro",
    "carbon emissions": "Mid-Tier Pro",
    "carbon accounting": "Mid-Tier Pro",
    "engineering economics": "Mid-Tier Pro",
    "payback period": "Mid-Tier Pro",
    "npv": "Mid-Tier Pro",
    "meio": "Mid-Tier Pro",
    "research ai": "Research Pack",
    "hypothesis test": "Research Pack",
    "hypothesis testing": "Research Pack",
    "anova": "Research Pack",
    "t-test": "Research Pack",
    "peer review": "Research Pack",
    "literature matrix": "Research Pack",
    "reproducible paper": "Research Pack",
    "paper-to-simulation": "Research Pack",
    "sample size": "Research Pack",
    # Keep conversational actions aligned with the Enterprise Plus menu.
    "advanced engineering copilot": "Enterprise Plus",
    "live industrial digital twin": "Enterprise Plus",
    "enterprise security & governance": "Enterprise Plus",
    "predictive maintenance digital twin": "Enterprise Plus",
    "autonomous global supply chain": "Enterprise",
    "closed-loop mega-factory": "Enterprise",
    "industrial symbiosis": "Enterprise",
    "urban mobility grid": "Enterprise",
    "humanitarian disaster logistics": "Enterprise",
    "local capability simulator": "Enterprise",
    "l-sims": "Enterprise",
    "industrial logistics resilience twin": "Enterprise Plus",
}


RESEARCH_PACK = "Research Pack"
BASE_TIERS = tuple(TIER_ORDER[:-1])
# What each base plan is called where it is sold and in the account record, and its price for 30 days.
PLAN_LABELS = {
    "Starter": "Starter Tier ($29)",
    "Mid-Tier Pro": "Mid-Tier Pro ($79)",
    "Professional": "Professional Tier ($129)",
    "Enterprise": "Enterprise Tier ($199)",
    "Enterprise Plus": "Enterprise Plus Tier ($399)",
}
PLAN_PRICES = {"Starter": 29, "Mid-Tier Pro": 79, "Professional": 129, "Enterprise": 199, "Enterprise Plus": 399}
RESEARCH_PACK_LABEL = "Research Pack ($30 add-on)"
RESEARCH_PACK_PRICE = 30

# Every name a plan has had. Names are compared whole: "Not Enterprise" is not "Enterprise".
_PLAN_NAMES = {
    "starter": "Starter", "starter tier": "Starter",
    "mid-tier pro": "Mid-Tier Pro", "mid-tier pro tier": "Mid-Tier Pro", "mid-tier": "Mid-Tier Pro", "pro": "Mid-Tier Pro",
    "free trial": "Mid-Tier Pro",
    "professional": "Professional", "professional tier": "Professional",
    "enterprise": "Enterprise", "enterprise tier": "Enterprise",
    "operations": "Enterprise", "industrial operations tier": "Enterprise",
    "enterprise plus": "Enterprise Plus", "enterprise plus tier": "Enterprise Plus",
    "industrial enterprise": "Enterprise Plus", "industrial enterprise tier": "Enterprise Plus",
    "research pack": RESEARCH_PACK, "research pack tier": RESEARCH_PACK, "research": RESEARCH_PACK,
    "research tier": RESEARCH_PACK, "research & innovation": RESEARCH_PACK,
}
_PRICE = re.compile(r"\(\s*\+?\$\s*\d[^()]*\)")


def _known_names(label: object) -> list[str | None]:
    """Canonical name of each part of a plan label such as "Enterprise Tier ($199) + Research Pack"."""
    parts = _PRICE.sub(" ", str(label or "")).split("+")
    return [_PLAN_NAMES.get(" ".join(part.casefold().split())) for part in parts]


def plan_parts(label: object) -> tuple[str, bool]:
    """Return (base plan, has the Research Pack). A label with an unknown part gives Starter only."""
    names = _known_names(label)
    bases = [name for name in names if name != RESEARCH_PACK]
    if None in names or len(bases) > 1:
        return "Starter", False
    return (bases[0] if bases else "Starter"), RESEARCH_PACK in names


def plan_label(base: str, research_pack: bool = False) -> str:
    """The label stored for a base plan, with or without the Research Pack."""
    return PLAN_LABELS[base] + (f" + {RESEARCH_PACK_LABEL}" if research_pack else "")


def plan_price(base: str, research_pack: bool = False) -> int:
    """Price in US dollars for 30 days."""
    return PLAN_PRICES[base] + (RESEARCH_PACK_PRICE if research_pack else 0)


def plan_at_sign_in(stored_label: object) -> str:
    """Return the plan to use for an account record.

    Until this release the Research Pack was stored in place of the base plan and opened everything
    up to Enterprise. Such a record no longer says which base plan the customer had, so the customer
    keeps that access until the paid period ends. Renewals name a base plan, which ends this rule.
    """
    if _known_names(stored_label) == [RESEARCH_PACK]:
        return plan_label("Enterprise", True)
    return str(stored_label or "Starter Tier")


def normalize_tier(value: str) -> str:
    """Return the canonical plan name: a base plan, "Research Pack", or "<base plan> + Research Pack"."""
    if _known_names(value) == [RESEARCH_PACK]:
        return RESEARCH_PACK
    base, research_pack = plan_parts(value)
    return f"{base} + {RESEARCH_PACK}" if research_pack else base


def tier_allows(current: str, required: str) -> bool:
    """Base plans are cumulative. The Research Pack opens research tools only and needs its own purchase.

    A requirement that is not a known plan name is refused.
    """
    base, research_pack = plan_parts(current)
    needed = _known_names(required)
    if len(needed) != 1 or needed[0] is None:
        return False
    if needed[0] == RESEARCH_PACK:
        return research_pack
    return BASE_TIERS.index(base) >= BASE_TIERS.index(needed[0])


def module_required_tier(module: str) -> Optional[str]:
    return MODULE_REQUIREMENTS.get(str(module).strip())


def audit_module_entitlement_coverage(modules: Iterable[str]) -> dict[str, object]:
    """Audit explicit tier-policy coverage for an observed module catalogue.

    A missing policy is reported as unresolved rather than being inferred to mean
    that the module is free or secure. This is an audit helper only: it does not
    authorize access or change the existing module-availability behavior.
    """
    catalog = unique_modules(modules)
    unmapped: list[str] = []
    invalid: list[dict[str, str]] = []

    for module in catalog:
        required = module_required_tier(module)
        if required is None:
            unmapped.append(module)
        elif required not in TIER_ORDER:
            invalid.append({"module": module, "required_tier": required})

    total = len(catalog)
    explicit = total - len(unmapped) - len(invalid)
    if total == 0:
        status = "EMPTY"
    elif not unmapped and not invalid:
        status = "COMPLETE"
    else:
        status = "INCOMPLETE"

    return {
        "status": status,
        "total_modules": total,
        "explicit_policy_count": explicit,
        "unmapped_count": len(unmapped),
        "unmapped_modules": unmapped,
        "invalid_policy_count": len(invalid),
        "invalid_policy_modules": invalid,
        "coverage_percent": round((100.0 * explicit / total), 2) if total else 0.0,
        "policy_source": "MODULE_REQUIREMENTS",
    }


def available_modules(tier: str, modules: Iterable[str]) -> list[str]:
    """Return only modules with an explicit policy that permits the current tier.

    Unknown/unmapped module names are withheld; catalog auditing should report
    them separately rather than accidentally making them available by default.
    """
    result = []
    for module in modules:
        name = str(module or "").strip()
        if not name:
            continue
        required = module_required_tier(name)
        if required is not None and tier_allows(tier, required):
            result.append(name)
    return result


def _looks_like_action_request(prompt: str) -> bool:
    p = re.sub(r"\s+", " ", str(prompt or "").strip().lower())
    return bool(re.search(
        r"\b(run|execute|perform|calculate|estimate|analy[sz]e|build|create|generate|export|clean|format|"
        r"compare|optimi[sz]e|fit|test|review|simulate|forecast|open|use|apply|do)\b",
        p,
    ))


def copilot_gate(prompt: str, tier: str) -> Optional[dict[str, str]]:
    p = re.sub(r"\s+", " ", str(prompt or "").strip().lower())
    if not _looks_like_action_request(p):
        return None

    # More specific phrases are evaluated first so a broad request cannot
    # accidentally bypass a package-specific capability gate.
    for phrase, required in sorted(COPILOT_TOOL_REQUIREMENTS.items(), key=lambda item: len(item[0]), reverse=True):
        if phrase in p and not tier_allows(tier, required):
            return {
                "required_tier": required,
                "current_tier": normalize_tier(tier),
                "phrase": phrase,
                "message": (
                    f"🔒 **{phrase.title()}** is outside your current package. "
                    f"Your package is **{normalize_tier(tier)}**; this capability requires "
                    f"**{required}**. I can still explain the method or help you use the "
                    f"capabilities included in your package."
                ),
            }
    return None


def copilot_capabilities(tier: str, allowed_modules: Iterable[str]) -> dict[str, object]:
    normalized = normalize_tier(tier)
    return {
        "tier": normalized,
        "modules": available_modules(normalized, allowed_modules),
        "can_research": tier_allows(normalized, "Research Pack"),
        "can_enterprise": tier_allows(normalized, "Enterprise"),
        "can_professional": tier_allows(normalized, "Professional"),
    }
