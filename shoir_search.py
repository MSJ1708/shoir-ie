"""Find a module or tool from the words an engineer types.

This file holds the one list of words for each module (``MODULE_WORDS``) and each tool (``TOOL_WORDS``). The tool
search, the module search and both recommenders use it. A word belongs here only if the screen really does that work.

Results are ranked: exact name, exact alias, start of the name, all words, some words. Finding something never grants
access: every screen still checks the plan.

Everything kept at module level is catalogue text, which is the same for every customer. Queries are never kept.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from functools import lru_cache
from typing import Any, Iterable, Mapping, Sequence

from shoir_tier_capabilities import MODULE_REQUIREMENTS, TIER_ORDER

# Phrases are separated by ";". They are matched after the same clean-up as the query, so one spelling of each is
# enough: "optimize" also covers "optimise", "optimizer" and "optimization", and "supplier" covers "suppliers".
_MODULE_WORDS = {
    # Starter
    "AI Copilot": "copilot; assistant; chatbot; ask a question; ask ai",
    "Excel Data Cleaning & Import": "excel; csv; xlsx; spreadsheet; clean data; data cleaning; import data; upload data; remove duplicates; messy data; clean table; upload file",
    "Industrial Workbook": "workbook; formula; worksheet; pivot table; edit spreadsheet",
    "Engineering Validation Center": "validate data; data quality; missing values; outlier; check my data; data profiling",
    "MILP Solvers": "milp; mip; lp; linear programming; integer programming; mixed integer programming; solver; pulp; cbc; optimization; which warehouse to open; warehouse assignment",
    "Inventory Playback": "stockout; stock out; overstock; excess stock; too much stock; too much inventory; stock level; stock simulation; inventory simulation; inventory history; running out of stock; reorder point; rop; reorder level; inventory policy; stock policy",
    "Core IE Tools": "eoq; economic order quantity; order quantity; lot size; oee; overall equipment effectiveness; availability performance quality",
    "Subscriptions": "subscription; billing; upgrade; subscription plan; pricing; support ticket",
    "Persistence": "save work; save workspace; restore workspace; backup; load saved work",
    "Facility Layout & Warehousing": "facility layout; plant layout; factory layout; slp; systematic layout planning; from to chart; relationship chart; rel chart; craft; material handling cost; block layout; warehouse layout",
    "Enterprise Integration & Collaboration": "collaboration; share work; comment; assign task",
    "Venture Studio": "startup; pilot; investor; customer discovery; business model; value evidence; hypothesis register",
    # Mid-Tier Pro
    "Industrial Data Model & Digital Thread": "data model; digital thread; master data; traceability",
    "Scenario Versioning & Comparison": "scenario version; scenario comparison; compare scenarios; baseline; branch scenario; scenario git; before and after; what if",
    "Localization & Multi-Currency": "currency; exchange rate; fx; localization; trade compliance; tariff; incoterm",
    "Production Bottleneck & Capacity Recovery Study": "bottleneck; constraint; constraint analysis; theory of constraints; toc; capacity recovery; lost capacity; slowest machine; slowest station; machine downtime; downtime; line stoppage; machine stops; machine keeps stopping; line keeps stopping; capacity shortfall",
    "Carbon Accounting": "carbon; co2; ghg; greenhouse gas; emission; carbon footprint; esg",
    "MEIO Matrix": "meio; multi echelon; multi echelon inventory optimization; safety stock; service level; buffer stock",
    "Fleet Routing": "fleet; truck; vehicle; delivery; dispatch; vehicle routing; vrp; tsp; route planning; travelling salesman",
    "Production Planning & Control (PPC)": "ppc; mps; master production schedule; mrp; material requirements planning; bom; bill of materials; aggregate planning; job shop; gantt; production planning; production schedule",
    "IoT Digital Twin": "iot; sensor; sensor limits; telemetry",
    "Slotting & Gantt": "slotting; warehouse slotting; putaway; sku location; pick face",
    "Warehouse Heatmap": "heatmap; warehouse congestion; picking; order picking; pick path; pick density; picker travel; warehouse picking",
    "Supplier Risk Matrix": "supplier; vendor; late supplier; late delivery; supplier risk; supplier scorecard; supplier performance; vendor rating; supplier selection; vendor selection; otif; on time in full; on time delivery",
    "Scenarios": "what if; what if analysis; stress test; scenario",
    "AGV Fleet Dispatcher": "agv; amr; automated guided vehicle; mobile robot",
    "Geospatial Network Designer": "center of gravity; facility location; site selection; warehouse location; freight cost; where to put a warehouse",
    "Lean Manufacturing & Shop Floor Operations": "lean; line balancing; assembly line balancing; kanban; vsm; value stream map; value stream mapping; 5s; oee; six big losses; takt; takt time; waste; muda; workplace audit; pull system; production balancing",
    "Quality Control, Six Sigma & Reliability": "spc; statistical process control; control chart; x bar chart; six sigma; dmaic; dpmo; sigma level; cp; cpk; process capability; capability; capability analysis; pp; ppk; fmea; failure mode; rpn; pareto; mtbf; defect; defect rate; scrap; quality control",
    "Engineering Economics & Finance": "npv; net present value; irr; payback; payback period; engineering economics; capital budgeting; depreciation; macrs; cvp; break even; replacement analysis; loan; time value of money; cost benefit; capex; cost; buy a new machine",
    # Professional
    "Advanced Planning & Scheduling": "aps; finite capacity; finite capacity scheduling; scheduling; machine scheduling; production scheduling; setup time; due date; job sequencing",
    "Quality Engineering & Reliability": "msa; measurement system analysis; gage r&r; gauge repeatability and reproducibility; doe; design of experiments; taguchi; factorial; anova; spc; control chart; fmea; reliability; quality engineering",
    "Capital Investment & Engineering Economics": "npv; irr; payback; investment; capital investment; capex; roi",
    "Workforce Engineering": "workforce; staffing; crew size; headcount; labor planning; skills matrix; line balancing; takt; takt time; operator balance; manpower; how many operators; shift planning; shift schedule; roster; rostering; staff scheduling",
    "Industrial Sustainability & LCA": "lca; life cycle assessment; life cycle analysis; energy; energy use; water; water use; waste; sustainability; environmental impact",
    "Benchmarking & Engineering Standards": "benchmark; benchmarking; industry benchmark; standards; compare kpi with industry",
    # Enterprise
    "Industrial Operating System": "kpi; otif; fpy; first pass yield; inventory turns; cycle time; kpi studio; method library; process mining; event log; conformance; data drift; model drift; dmaic; a3; kaizen; continuous improvement; template; platform health; decision verification",
    "Global Project & Digital Thread": "project; project register; digital thread; traceability; link evidence",
    "Manufacturing Execution System": "mes; work order; production order; genealogy; lot traceability; wip; work in progress; dispatch list; shop floor control",
    "Industrial Simulation Lab": "simulation; discrete event simulation; des; queue simulation; agent based; system dynamics; replication; warm up; confidence interval",
    "3D Factory Designer": "3d; 3d layout; factory design; plant design; floor design",
    "Industrial Connectivity Hub": "erp; sap; oracle; wms; api connector; connector; opc ua; opcua; mqtt; plc; scada; sql; rest api; database connection",
    "Multi-Objective Optimization": "multi objective; pareto front; pareto frontier; trade off; conflicting goals",
    "Robust & Resilient Optimization": "robust; robust optimization; resilience; uncertainty; worst case",
    "Engineering Model Registry": "model registry; model version; model governance",
    "Experiment Lab": "experiment; run scenarios; scenario experiment",
    "Experiment Engine": "doe; design of experiments; randomized experiment; bootstrap; replication; effect size",
    "Industrial Control Center": "control center; operations dashboard; health dashboard; kpi overview",
    "ShadowShift — Micro-Loss & Recovery Intelligence": "micro stop; minor stop; micro loss; small stops; short stoppage; interruption",
    "Autonomous Global Supply Chain & Resilient Logistics Network": "supply chain resilience; logistics network; supply disruption; supply chain risk; multi supplier network",
    "Zero-Waste Closed-Loop Mega-Factory (Industrial Symbiosis Engine)": "industrial symbiosis; circular economy; by product; zero waste; heat recovery; recycling",
    "Real-Time Urban Mobility & Smart Infrastructure Grid": "urban mobility; traffic; transit; smart city; signal timing",
    "Fully Automated Emergency Response & Humanitarian Disaster Logistics System": "humanitarian; disaster relief; emergency response; relief stock",
    "L-SIMS — Local Capability & Dynamic Industrial Readiness Simulator": "l-sims; lsims; local manufacturing; localization readiness; domestic capacity; reshoring",
    "Engineering Decision Center": "decision; decision log; decision register; approval; sign off",
    "Industrial Data Platform": "data catalog; dataset; dataset register; data ingestion; data lineage; data platform",
    "Advanced ML Demand Forecasting": "forecast; demand forecast; demand planning; sales forecast; seasonality; promotion; weather; time series; predict demand; machine learning",
    "Team Workspaces & RBAC": "team; rbac; role; permission; team access; user access; share workspace; role based access",
    "Executive Report Center": "report; executive report; board report; management report; powerpoint; pptx; pdf report; presentation; slides",
    "Monte Carlo Sim": "monte carlo; monte carlo simulation; stochastic; lead time demand; lead time variability; probability; risk simulation",
    "Sensitivity Analysis": "sensitivity; sensitivity analysis; tornado; tornado chart; cost driver",
    "Digital Twin & Discrete-Event Simulation": "des; discrete event simulation; queue; queuing; queueing theory; simulation; digital twin; machine starvation; waiting line; waiting time; material flow; long queue",
    "FastAPI Gateway": "fastapi; api request; rest api",
    "Webhook Alerts": "webhook; slack; microsoft teams; alert message; notification",
    "Agentic Workflows": "workflow; automation; agent; automate a process; purchase order draft",
    "Control Tower": "control tower; multi site; all sites; project overview",
    "Cryptographic Ledger": "ledger; tamper check; hash chain; blockchain",
    "Predictive Maintenance Hub": "predictive maintenance; pdm; vibration; condition monitoring; maintenance; maintenance schedule; machine failure; machine breakdown; machine keeps breaking; remaining life; asset health; cmms; preventive maintenance",
    "Human Factors & Ergonomics (NIOSH)": "ergonomics; niosh; lifting; lifting index; lifting equation; back injury; back pain; manual handling; rula; reba; posture; human factors; safety; risk register; time study; standard time; stopwatch study; mtm; pmts; motion study; work measurement; fatigue",
    "Green IE & Sustainability": "scope 1; scope 2; scope 3; iso 50001; energy management; lca; green; sustainability; environmental",
    # Enterprise Plus
    "Advanced Engineering Copilot": "multi step workflow; engineering copilot",
    "Live Industrial Digital Twin": "live digital twin; live state; live telemetry",
    "Enterprise Security & Governance": "security; governance; retention; audit log; sso; single sign on; access policy",
    "Predictive Maintenance Digital Twin": "remaining useful life; rul; failure prediction; degradation",
    "Autonomous Kinetic-Digital Twin (AKDT) for Industrial Logistics Resilience": "akdt; edge buffering; logistics resilience",
    # Research Pack
    "Research AI": "research assistant; research protocol; research question; study design; manuscript",
    "Statistical Hypothesis Testing": "t test; anova; chi square; hypothesis test; statistical test; p value; significance test; mann whitney; compare two means",
    "Literature & Citation Matrix": "literature review; citation; reference manager; bibtex; papers; bibliography",
    "Advanced Regression Analysis": "regression; linear regression; ols; ridge; lasso; polynomial regression; curve fitting; correlation; multiple regression",
    "Paper-to-Simulation Auto-Engine": "paper to simulation; reorder point paper",
    "Adversarial AI Peer-Review Swarm": "peer review; referee; reviewer questions",
    "Evidence Degradation & Decision-Readiness Lab": "evidence quality; stale evidence; decision readiness; missing evidence",
    "LaTeX Document Formatter": "latex; tex; paper formatting; ieee format; journal paper; write a paper",
    "Live Reproducible Paper Canvas": "reproducible figure; paper figure",
    "Adversarial Chaos & Shock Injector": "shock; stock policy disruption; chaos test",
    "Adversarially Stressed Synthetic Industrial Twins": "synthetic data; simulated data; test data",
    "Automated Theory-to-Code Formalizer": "theory to code; pyomo; model code",
    "Real-Time Quantum-Classical Hybrid Optimization Router": "quantum; qubo",
    "Automated Code-to-Formal-Proof Verifier": "code review; proof",
    "Decentralized Cryptographic Reproducibility Vault": "checksum; reproducibility; file hash",
    "Autonomous Parametric Surrogate Swarm": "surrogate model; policy comparison",
    "🔌 Edge-Connected IoT Digital Twin Bridge": "sensor tag; edge device; alarm rule",
    "🔌 Universal Cross-Domain Mathematical Isomorphism Engine (UCMIE)": "ucmie; isomorphism; analogy",
    "🔄 Autonomous Epistemic Cross-Disciplinary Falsification Matrix (AE-FRESM)": "ae-fresm; falsification; test predictions",
    "Autonomous Cognitive Operations & Zero-Knowledge Mesh (ACO-ZKMS)": "aco-zkms; by product exchange; transfer price",
    "⚡ ACO-ZKMS Master Engine": "aco-zkms master",
}

_TOOL_WORDS = {
    "T001": "home; home page; start page; dashboard",
    "T002": "guided study; study plan; wizard; where do i start; which tool; which method; getting started",
    "T003": "search; command center; find a tool",
    "T004": "project; project manager; project management",
    "T005": "autosave; save work; version history; restore; backup",
    "T006": "undo; redo; recover; recovery",
    "T007": "error; error message; crash; diagnose error; something went wrong",
    "T008": "formula; assumption; show formula; how is this calculated",
    "T009": "status; readiness; capability status; which tools work",
    "T010": "help; tutorial; how to; documentation; user guide",
    "T011": "import; import data; upload; upload file; csv; excel; xlsx",
    "T012": "multi sheet; sheet mapping; workbook mapping",
    "T013": "data quality; missing values; duplicates; outlier; data profiling; check my data",
    "T014": "clean data; data cleaning; remove duplicates; messy data; cleaning",
    "T015": "field mapping; column mapping; map columns; rename columns",
    "T016": "unit conversion; convert units; currency; currency conversion; exchange rate; fx",
    "T017": "join; merge; merge tables; combine files; vlookup; lookup; combine data",
    "T018": "time series; resample; timestamp; time zone",
    "T019": "synthetic data; sample data; demo data; test data; generate data",
    "T020": "data lineage; dataset version; data version; lineage",
    "T021": "time study; standard time; stopwatch study; stopwatch; normal time; work measurement; allowance; performance rating; observed time; cycle time study; time and motion study; motion study",
    "T022": "work sampling; activity sampling; idle time; utilization study; ratio delay",
    "T023": "takt; takt time; tact time; capacity; capacity calculator; required rate; production rate; cycle time",
    "T024": "line balancing; line balance; assembly line balancing; workstation balancing; balance the line; precedence diagram; salbp; how many stations; uneven workload",
    "T025": (
        "bottleneck; bottle neck; bottleneck analysis; capacity bottleneck; constraint; constraint analysis; constraint analyzer; "
        "production bottleneck; line bottleneck; process bottleneck; bottleneck and constraint analyzer; "
        "theory of constraints; toc; slowest machine; slowest station; capacity shortfall; capacity constraint; throughput"
    ),
    "T026": (
        "oee; overall equipment effectiveness; equipment effectiveness; equipment loss analysis; loss analysis; "
        "downtime loss analysis; six big losses; machine downtime; downtime; machine stops; line keeps stopping; "
        "machine keeps stopping; equipment availability; teep; machine utilization; minor stops; speed loss"
    ),
    "T027": "vsm; value stream map; value stream; value stream mapping; smed; changeover; changeover time; setup time reduction; quick changeover; long changeover; setup time; wip; lead time; process flow; muda; non value added; long setup",
    "T028": "pareto; pareto chart; 80 20; root cause; root cause analysis; rca; 5 why; five why; why why analysis; fishbone; ishikawa; cause and effect",
    "T029": "5s; 5s audit; workplace audit; housekeeping; workplace organization; sort set shine",
    "T030": "a3; a3 report; kaizen; kaizen event; continuous improvement; pdca; ci project; improvement project",
    "T031": "spc; statistical process control; control chart; control limits; imr; i-mr chart; individuals chart; moving range; x bar chart; x bar r; out of control; shewhart; process variation",
    "T032": "cpk; cp; cp and cpk; pp; ppk; process capability; capability; capability analysis; capability study; six sigma; sigma level; spec limits; out of spec; tolerance",
    "T033": "gage r&r; gage repeatability and reproducibility; msa; measurement system; measurement system analysis; measurement error; grr; repeatability; reproducibility study; inspectors disagree",
    "T034": "aql; acceptance sampling; sampling plan; lot acceptance; incoming inspection; oc curve; inspection sample; lot inspection",
    "T035": "doe; design of experiments; taguchi; factorial; factorial design; factorial experiment; main effects; interaction effects; process parameters",
    "T036": "anova; regression; linear regression; one way anova; least squares; r squared; correlation; trend line",
    "T037": "t test; hypothesis test; welch; two sample test; significance test; p value; compare two means; before after test",
    "T038": "fmea; pfmea; dfmea; rpn; risk priority number; failure mode; failure modes and effects analysis; failure mode effect",
    "T039": "capa; 8d; eight disciplines; corrective action; preventive action; nonconformance; ncr; customer complaint",
    "T040": "copq; cost of poor quality; cost of quality; scrap; scrap rate; rework; defect; defect rate; too much scrap; high scrap; too many defects; quality cost",
    "T041": "weibull; life data; b10; b10 life; bathtub curve; failure distribution; time to failure",
    "T042": "mtbf; mttr; mean time between failures; mean time to repair; availability; breakdown; machine breakdown; machine keeps breaking; repair time",
    "T043": "pm; preventive maintenance; maintenance schedule; maintenance plan; service interval; tpm; total productive maintenance; maintenance",
    "T044": "rcm; reliability centered maintenance; maintenance strategy",
    "T045": (
        "spare parts; spares; critical spares; spares planner; spare parts critical planner; spare parts and criticality planner; "
        "parts criticality; criticality planner; maintenance spares; mro; mro inventory"
    ),
    "T046": "ergonomics; niosh; lifting; lifting index; lifting equation; rnle; back injury; back pain; manual handling; heavy lifting; rula; reba; posture; msd",
    "T047": "jsa; jha; job safety analysis; job hazard analysis; hazard; hazard register; risk assessment; hira; hazard identification; safety; risk matrix",
    "T048": "anomaly; anomaly detection; sensor spike; condition monitoring; vibration; predictive maintenance; abnormal reading; equipment monitoring",
    "T049": "maintenance backlog; work order priority; work order backlog; maintenance prioritization; overdue maintenance; overdue work orders",
    "T050": "trir; ltir; ltifr; incident rate; accident rate; safety incident; accidents; lost time injury; near miss",
    "T051": "forecast; forecasting; demand forecast; demand forecasting; sales forecast; moving average; demand planning; predict demand; holt winters; exponential smoothing",
    "T052": "s&op; sop planning; planning; sales and operations planning; aggregate planning; production plan; demand and supply balance; mps; master production schedule",
    "T053": "scheduling; production scheduling; production schedule; job shop; job shop scheduling; finite capacity; machine scheduling; gantt; gantt chart; sequencing; job sequencing; aps; late jobs; missed due dates",
    "T054": "mrp; material requirements planning; bom; bill of materials; net requirements; planned order; material shortage; component shortage; waiting for parts; waiting for material; material planning",
    "T055": (
        "inventory; inventory optimization; inventory policy; inventory policy optimizer; inventory management; inventory control; "
        "reorder point; rop; reorder level; economic order quantity; eoq; order quantity; lot size; safety stock; service level; "
        "stockout; stock out; running out of stock; too much stock; too much inventory; excess stock; excess inventory; overstock; "
        "newsvendor; newsboy; buffer stock; min max stock; how much to order; when to reorder; stock control; reduce inventory"
    ),
    "T056": "abc; abc analysis; xyz; xyz analysis; abc xyz; sku classification; inventory classification; slow moving stock; slow movers",
    "T057": "shift planning; shift schedule; shift roster; rostering; roster; workforce planning; staff scheduling; staffing; nurse scheduling; crew scheduling; labor scheduling",
    "T058": "supplier; vendor; supplier scorecard; vendor scorecard; vendor rating; supplier rating; supplier performance; supplier risk; late supplier; late delivery; otif; on time in full; on time delivery; supplier evaluation; supplier selection; supplier is always late; unreliable supplier",
    "T059": (
        "slotting; warehouse slotting; warehouse picking; picking; order picking; picking optimizer; slotting optimizer; pick path; "
        "warehouse slotting and picking optimizer; workhouse slotting and picking optimizer; warehouse; sku placement; "
        "pickers walk too far; travel distance"
    ),
    "T060": "supply chain; supply chain network; transportation problem; transshipment; shipping cost; distribution network; logistics network; allocation of supply",
    "T061": "milp; mip; lp; linear programming; integer programming; mixed integer programming; optimization; simplex; solver; warehouse assignment",
    "T062": "infeasible; infeasible model; unbounded; solver error; solver diagnostics; shadow price; solve my own model; constraint check",
    "T063": "assignment problem; assignment; hungarian; hungarian method; hungarian algorithm; assign tasks; assign jobs to machines; job assignment",
    "T064": "vrp; vehicle routing; vehicle routing problem; tsp; travelling salesman; travelling salesman problem; route planning; delivery routes; truck routing; milk run; vrptw; route optimization; fleet routing",
    "T065": "facility layout; plant layout; factory layout; slp; systematic layout planning; from to chart; relationship chart; craft; material handling; block layout; warehouse layout; department layout",
    "T066": "cutting stock; bin packing; nesting; trim loss; cut list; offcut; bar cutting; roll cutting",
    "T067": "multi objective; pareto front; pareto frontier; trade off; topsis; goal programming; conflicting goals",
    "T068": "sensitivity; sensitivity analysis; robust; robust optimization; uncertainty; worst case; stress test",
    "T069": "facility location; network flow; location; minimum cost flow; plant location; p median; warehouse location; which site to open; hub location",
    "T070": "queue; queuing; queueing theory; waiting line; waiting time; m/m/1; service time; arrival rate; long queue; kingman; littles law; utilization",
    "T071": (
        "des; discrete event emulation; discrete events emulation; discrete events simulation; discrete event simulation; "
        "discrete event simulator; factory process simulation; queue simulation; des engine; simulation; simulate; simulate a line; "
        "process simulation; factory simulation; production simulation"
    ),
    "T072": "monte carlo; monte carlo simulation; risk simulation; probability distribution; stochastic; risk analysis; probabilistic",
    "T073": "what if; what if analysis; scenario; compare scenarios; scenario comparison; baseline comparison; before and after",
    "T074": "digital twin; digital twin calibration; calibration; model calibration; simulation validation",
    "T075": "forecast error; mape; forecast accuracy; forecast bias; model drift; drift; tracking signal; forecast is wrong",
    "T076": "process mining; event log; process variant; process discovery; conformance; spaghetti diagram",
    "T077": "energy; energy use; energy consumption; energy cost; energy intensity; kwh; electricity; electricity bill; iso 50001; high energy bill",
    "T078": "carbon; carbon footprint; co2; ghg; greenhouse gas; emission; lca; life cycle assessment; scope 1; scope 2; scope 3; esg",
    "T079": "water; waste; water use; waste reduction; mass balance; yield loss; material loss; water consumption",
    "T080": "disruption; disruption simulation; shock; supply disruption; resilience; business continuity",
    "T081": (
        "npv; net present value; irr; internal rate of return; payback; payback period; engineering economics; engineering economy; "
        "engineering cost calculator; engineer cost calculator; cost calculator; npv calculator; irr calculator; payback calculator; "
        "capital budgeting; capex; investment; investment appraisal; discounted cash flow; dcf; cash flow; time value of money; "
        "is this machine worth buying; buy a new machine"
    ),
    "T082": "variance analysis; cost variance; price variance; usage variance; standard cost; standard costing; product cost; costing; material variance",
    "T083": "roi; return on investment; savings; cost savings; benefit tracking; prove savings",
    "T084": "project portfolio; project ranking; project selection; prioritize projects; weighted scoring; decision matrix; rank projects",
    "T085": "sample size; power analysis; statistical power; how many samples; how many observations",
    "T086": "hypothesis register; evidence; hypothesis; findings",
    "T087": "reproducibility; replication package; reproducibility pack",
    "T088": "literature review; citation; references; papers; bibliography; bibtex",
    "T089": "student; practice; exercise; quiz; learn; training; homework; practice problem; learn industrial engineering",
    "T090": "latex; research report; methods section; write a paper; journal paper; thesis",
    "T091": "team; comment; review; collaboration; share project; assign review",
    "T092": "decision log; decision register; approval; sign off; approval workflow; decision",
    "T093": "workflow; workflow builder; automation; chain tools; pipeline",
    "T094": "kpi; kpi dashboard; alert; threshold alert; kpi alert; dashboard alert",
    "T095": "report; export; pdf; powerpoint; pptx; pdf report; executive report; excel export; presentation",
    "T096": "erp; sap; oracle; wms; rest api; integration; connector; mes integration; connect erp",
    "T097": "api; sdk; plugin; plug in; developer",
    "T098": "sso; single sign on; oidc; mfa; two factor; audit log; identity; login security",
    "T099": "retention; data retention; gdpr; delete data; governance; data governance; recovery snapshot",
    "T100": "support; contact support; report a problem; bug; support ticket; incident",
}


def _split(phrases: str) -> tuple[str, ...]:
    return tuple(phrase.strip() for phrase in phrases.split(";") if phrase.strip())


MODULE_WORDS = {name: _split(phrases) for name, phrases in _MODULE_WORDS.items()}
TOOL_WORDS = {tool_id: _split(phrases) for tool_id, phrases in _TOOL_WORDS.items()}

# Methods that people look for and that no screen calculates. A search still shows the nearest tool, with this note.
METHOD_NOTES = {
    "rula; reba; posture": "RULA and REBA posture scores are not available. The nearest tool checks lifting tasks only (NIOSH).",
    "newsvendor; newsboy": "There is no newsvendor (single-period) model. The nearest tool covers EOQ, safety stock and reorder point.",
    "taguchi": "Taguchi arrays and signal-to-noise ratios are not available. The nearest tool analyses complete two-level factorials.",
    "smed; changeover; quick changeover": "There is no SMED worksheet. The nearest tool shows how changeover time adds to lead time.",
    "vrp; vrptw; tsp; vehicle routing; travelling salesman; delivery routes; route planning; milk run": "No screen calculates vehicle routes. Fleet Routing keeps a list and a map of your vehicles.",
    "shift planning; shift schedule; roster; rostering; staff scheduling; nurse scheduling; crew scheduling": "No screen assigns people to shifts. Workforce Engineering estimates how many people you need.",
    "fishbone; ishikawa": "There is no fishbone diagram. The nearest tool has a Pareto chart and 5 Whys.",
}

_MAX_QUERY = 300  # characters; longer text is cut so that a pasted document stays cheap
_STOP_WORDS = frozenset(
    "a an and are at be by can do does for from get have how i in is it me my need of on or our please "
    "should that the this to use using want we what which with you your".split()
)
# Other trades' words that are one letter away from a word used here, such as casting and costing.
_NOT_TYPING_ERRORS = frozenset("casting coating plating printing welding slating wedding staple hating mating dating".split())
_MISSPELLINGS = {
    "guage": "gage", "maintainance": "maintenance", "maintenence": "maintenance", "artefact": "artifact",
    "catalogue": "catalog", "programme": "program", "gauge": "gage", "tyre": "tire", "mould": "mold",
    "litre": "liter", "metre": "meter", "queueing": "queuing", "fulfilment": "fulfillment", "ageing": "aging",
    "stats": "statistics", "analyses": "analysis", "tact": "takt", "preventative": "preventive",
}


def _stem(word: str) -> str:
    """Reduce a word to a common form, so that plural, British, -ing, -er and -ation forms match each other.

    The same rules are applied to the catalogue and to the query, so a stem does not have to be a real word.
    """
    word = _MISSPELLINGS.get(word, word)
    if not 4 <= len(word) <= 40 or not word.isalpha() or not word.isascii() or word == "mape":  # not a form of "map"
        return word
    if len(word) > 4 and word.endswith("ies"):
        word = word[:-3] + "y"
    elif re.search(r"(?:x|ch|sh|ss|zz)es$", word):
        word = word[:-2]
    elif word.endswith("s") and not word.endswith(("ss", "us", "is")):
        word = word[:-1]
    word = _MISSPELLINGS.get(word, word)
    if re.match(r"anal(?:y[sz])", word):
        return "analyz"
    word = re.sub(r"is(e|ed|er|ing|ation)$", r"iz\1", word)
    word = re.sub(r"our$", "or", word)
    word = re.sub(r"([bt])re$", r"\1er", word)
    word = re.sub(r"([aeiou])ll(ing|ed|er)$", r"\1l\2", word)
    word = re.sub(r"ical$", "ic", word)
    word = re.sub(r"bility$", "ble", word)
    word = re.sub(r"izations?$", "ize", word)
    word = re.sub(r"(\w{3,})ement$", r"\1e", word)
    word = re.sub(r"(\w{4,})ment$", r"\1", word)
    word = re.sub(r"(\w{2,}(?:[aeiouc][ts]|ent))(?:ion|or|ive)$", r"\1", word)
    stripped = re.sub(r"(?:ing|ed|(?<!i)er)$", "", word)
    if stripped != word and len(stripped) >= (4 if word.endswith("er") else 3) and re.search(r"[aeiouy]", stripped):
        word = re.sub(r"([bdgmnprt])\1$", r"\1", stripped)
    return word[:-1] if len(word) >= 4 and word.endswith("e") else word


def _raw_words(text: Any) -> list[str]:
    text = unicodedata.normalize("NFKD", str(text or "")).casefold()
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"['’`]", "", text).replace("_", " ")
    # Join initials: O.E.E., r&r, m/m/1, 5-s.
    text = re.sub(r"\b[a-z0-9](?:\s?[./&-]\s?[a-z0-9]\b)+", lambda m: re.sub(r"\W", "", m.group()), text)
    words = [word for word in re.findall(r"\w+", text) if word not in _STOP_WORDS]
    joined: list[str] = []
    for word in words:  # "gage r and r", "5 s"
        if len(word) == 1 and joined and joined[-1][0] == " ":
            joined[-1] += word
        else:
            joined.append(" " + word if len(word) == 1 else word)
    return [word.strip() for word in joined]


def _stems(text: Any) -> tuple[str, ...]:
    return tuple(_stem(word) for word in _raw_words(text))


def _one_edit_apart(a: str, b: str) -> bool:
    """True if one inserted, missing, wrong or swapped letter turns one word into the other."""
    if a == b or abs(len(a) - len(b)) > 1:
        return a == b
    start = 0
    while start < min(len(a), len(b)) and a[start] == b[start]:
        start += 1
    rest_a, rest_b = a[start:], b[start:]
    if len(a) == len(b):
        return rest_a[1:] == rest_b[1:] or (rest_a[:2] == rest_b[:2][::-1] and rest_a[2:] == rest_b[2:])
    return rest_a[1:] == rest_b or rest_a == rest_b[1:]


_LISTED_WORDS = frozenset(
    stem for phrases in (*MODULE_WORDS.values(), *TOOL_WORDS.values()) for phrase in phrases for stem in _stems(phrase)
)


class SearchIndex:
    """A ranked search over catalogue entries given as (key, name, other names, description)."""

    def __init__(self, entries: Iterable[tuple[str, str, Sequence[str], str]]) -> None:
        self._entries = []
        self._vocabulary: dict[str, set[str]] = {}
        uses: Counter[str] = Counter()
        for key, name, aliases, description in entries:
            phrases = [_stems(name), *(_stems(alias) for alias in aliases)]
            phrases = [phrase for phrase in phrases if phrase]
            strong = {word for phrase in phrases for word in phrase}
            every = strong | set(_stems(description))
            self._entries.append((key, _stems(name), phrases, strong, every))
            uses.update(every)
            for word in _raw_words(" ".join((name, *aliases, description))):
                self._vocabulary.setdefault(_stem(word), set()).add(word)
        total = len(self._entries) + 1
        self._weights = {word: math.log(total / count) + 0.1 for word, count in uses.items()}
        self._unknown_weight = math.log(total) + 0.1

    def _known(self, word: str) -> frozenset[str]:
        stem = _stem(word)
        return frozenset({stem}) if stem in self._vocabulary else frozenset()

    def _similar(self, word: str) -> frozenset[str]:
        """Words that start with this one, or else words that are one typing error away from it."""
        if _stem(word) in _LISTED_WORDS:
            return frozenset()  # a real word that this catalogue does not have, such as CAPA: do not guess "capacity"
        if len(word) >= 3:
            starts = {stem for stem, forms in self._vocabulary.items() if any(form.startswith(word) for form in forms)}
            if starts:
                return frozenset(starts)
        if len(word) < 5 or word in _NOT_TYPING_ERRORS or not word.isalpha():
            return frozenset()
        stem = _stem(word)
        near = {
            known for known, forms in self._vocabulary.items()
            if len(known) >= 4 and (_one_edit_apart(stem, known) or any(_one_edit_apart(word, form) for form in forms))
        }
        return frozenset({known for known in near if known[0] == word[0]} or near)

    def _terms(self, query: str) -> list[frozenset[str]]:
        """The meaning of each typed word, as the set of catalogue words it may stand for (empty if unknown)."""
        words = _raw_words(str(query or "")[:_MAX_QUERY])
        terms: list[frozenset[str]] = []
        position = 0
        while position < len(words):
            word = words[position]
            known = self._known(word)
            following = words[position + 1] if position + 1 < len(words) else ""
            if following and not (known and self._known(following)) and self._known(word + following):
                terms.append(self._known(word + following))  # "bottle neck"
                position += 2
                continue
            position += 1
            halves = next(
                ((word[:cut], word[cut:]) for cut in range(3, len(word) - 2)
                 if self._known(word[:cut]) and self._known(word[cut:])), None,
            ) if not known and len(word) >= 8 else None
            similar = known or self._similar(word)
            if not similar and halves:  # "leadtime"
                terms.extend(self._known(half) for half in halves)
            else:
                terms.append(similar)
        return terms

    def search(self, query: str, some_words: bool = True) -> list[str]:
        """Return the matching keys, best first. With ``some_words=False``, leave out loose matches."""
        terms = self._terms(query)
        if not terms:
            return []
        last = _stem(_raw_words(str(query)[:_MAX_QUERY])[-1])
        weights = [max((self._weights[word] for word in term), default=self._unknown_weight) for term in terms]
        found = []
        for order, (key, name, phrases, strong, every) in enumerate(self._entries):
            result = self._rank(terms, last, weights, name, phrases, strong, every)
            if result:
                found.append((*result, order, key))
        found.sort()
        if found and found[0][0] < 4:
            found = [item for item in found if item[0] < 4]
        elif found and found[0][1] == 0:
            found = [item for item in found if item[1] == 0]
        elif not some_words:
            found = []
        return [item[-1] for item in found]

    @staticmethod
    def _rank(terms, last, weights, name, phrases, strong, every) -> tuple[int, int, float] | None:
        """Return (rank, step within the rank, minus the score), where lower is better."""
        def same(phrase: Sequence[str]) -> bool:
            return len(phrase) == len(terms) and all(word in term for word, term in zip(phrase, terms))

        if same(name):
            return 0, 0, 0.0
        named = all(term & set(name) for term in terms)
        if any(same(phrase) for phrase in phrases):
            return 1, 0 if named else 1, 0.0
        # The last word may still be unfinished: "maintenance back" is the start of "Maintenance Backlog Optimizer".
        begins = len(name) >= len(terms) and all(word in term for word, term in zip(name, terms[:-1]))
        if begins and (name[len(terms) - 1] in terms[-1] or len(last) >= 3 and name[len(terms) - 1].startswith(last)):
            return 2, 0, 0.0
        if all(term & strong for term in terms):
            together = any(all(term & set(phrase) for term in terms) for phrase in phrases)
            return 3, 0 if named else 1 if together else 2, 0.0
        if all(term & every for term in terms):
            return 3, 3, 0.0
        covered = sum(weight for term, weight in zip(terms, weights) if term & strong)
        whole = [
            sum(max(weight for term, weight in zip(terms, weights) if word in term) for word in set(phrase))
            for phrase in phrases if all(any(word in term for term in terms) for word in phrase)
        ]
        if whole:
            return 4, 0, -(max(whole) + covered / 100)
        described = sum(weight for term, weight in zip(terms, weights) if term & every)
        if covered and described * 2 > sum(weights):
            return 4, 1, -(covered + described / 100)
        return None


def _metadata_text(metadata: Any) -> tuple[tuple[str, ...], str]:
    """Return a module's own search words and its description from the app's catalogue."""
    if not isinstance(metadata, Mapping):
        return (), str(metadata or "")

    def values(*keys: str) -> list[str]:
        found: list[str] = []
        for key in keys:
            value = metadata.get(key)
            found.extend(map(str, value) if isinstance(value, (list, tuple, set)) else [str(value)] if value else [])
        return found

    words = values("keywords", "aliases", "tags")
    return tuple(words), " ".join(values("category", "group", "description", "summary", "when", "example", "route"))


@lru_cache(maxsize=8)
def _module_index(entries: tuple[tuple[str, tuple[str, ...], str], ...]) -> SearchIndex:
    # With an equal match, the module that needs the lower plan comes first.
    ordered = sorted(entries, key=lambda entry: _plan_position(entry[0]))
    return SearchIndex((name, name, (*MODULE_WORDS.get(name, ()), *words), text) for name, words, text in ordered)


def _plan_position(module: str) -> int:
    plan = MODULE_REQUIREMENTS.get(module)
    return TIER_ORDER.index(plan) if plan in TIER_ORDER else len(TIER_ORDER)


def find_modules(
    query: str,
    modules: Iterable[str],
    module_metadata: Mapping[str, Any] | None = None,
    some_words: bool = True,
) -> list[str]:
    """Return the modules that match the query, best first. An empty query matches nothing."""
    names = dict.fromkeys(str(module) for module in modules)
    # The index always covers the whole catalogue, so that a result does not depend on the customer's plan.
    catalogue = dict.fromkeys((*MODULE_REQUIREMENTS, *names))
    entries = tuple((name, *_metadata_text((module_metadata or {}).get(name))) for name in catalogue)
    return [name for name in _module_index(entries).search(query, some_words) if name in names]


def recommend(prompt: str, modules: Iterable[str] = tuple(MODULE_REQUIREMENTS)) -> str | None:
    """Return the module that fits the request, or None. A loose match on some words is not enough."""
    return next(iter(find_modules(prompt, modules, some_words=False)), None)


def method_note(query: str) -> str:
    """Say so when the query names a method that no screen calculates."""
    typed = " ".join(_stems(str(query or "")[:_MAX_QUERY]))
    for phrases, note in METHOD_NOTES.items():
        if any(f" {' '.join(_stems(phrase))} " in f" {typed} " for phrase in _split(phrases)):
            return note
    return ""


__all__ = ["METHOD_NOTES", "MODULE_WORDS", "TOOL_WORDS", "SearchIndex", "find_modules", "method_note", "recommend"]
