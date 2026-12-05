from __future__ import annotations

import io
import json
import zipfile

import pandas as pd
from docx import Document
from pptx import Presentation

from shoir_research_deliverables import (
    build_abstract_docx,
    build_abstract_text,
    build_oral_presentation_pptx,
    build_paper_docx,
    build_poster_pptx,
    build_qa_guide,
    build_readiness_report,
    build_submission_bundle,
    dataset_profile,
)


def complete_brief():
    return {
        "title":"Beyond Downtime",
        "project_type":"Supply Chain & Logistics case study",
        "authors":"Test Author",
        "affiliation":"University",
        "contact":"test.author@example.test",
        "conference":"Research conference",
        "research_question":"How does the proposed policy affect the primary operational outcome?",
        "problem_statement":"A documented operational problem requires a measurable improvement.",
        "objectives":"Compare the baseline with the defined improvement scenario using the same demand assumptions.",
        "background":"The case is motivated by a documented operating need.",
        "literature_review":"The reviewed literature is compared against the defined operational problem and research gap.",
        "data_source":"Authorized, de-identified operational records with source and date range recorded in the case log.",
        "data_collection":"Records are cleaned using documented inclusion rules and unit checks.",
        "methodology":"A constrained network optimization model compares the baseline and proposed policy.",
        "results":"The computed findings are recorded in the saved analysis outputs and reconciled to the source data.",
        "statistical_analysis":"The selected statistical tests and uncertainty measures are recorded with their assumptions.",
        "validation":"Capacity, inventory balance and objective values are independently reconciled.",
        "discussion":"Interpretation must remain within the observed case and model assumptions.",
        "conclusion":"The conclusions are limited to the verified analysis outputs and stated model scope.",
        "limitations":"The model is single-echelon and does not include lead times or stochastic demand.",
        "references":"Mock Bibliographic Record (2024). Test-only reference fixture; not a real citation.",
        "keywords":"supply chain, operations research, inventory",
        "case_context":"A real operating case; organization and personal details are anonymized.",
        "baseline_definition":"The current sourcing and inventory process based on the authorized case data.",
        "improvement_scenario":"A time-phased sourcing and inventory plan.",
        "data_is_synthetic":False,
        "data_permission_confirmed":False,
        "evidence_reviewed":False,
        "first_author_confirmed":False,
        "author_led_work_confirmed":False,
        "references_verified":False,
        "dual_entry_permission_confirmed":False,
        "data_governance_reviewed":False,
        "official_templates_confirmed":False,
    }


def test_readiness_audit_is_conservative_and_never_self_certifies_submission():
    brief = complete_brief()
    brief["results"] = "[Insert actual computed results here.]"
    report = build_readiness_report(brief, has_dataset=True)
    assert report["submission_ready"] is False
    assert report["status"] == "IN_PROGRESS"
    assert any("placeholder text remains" in item for item in report["workstreams"]["Undergraduate Student Paper"]["missing"])
    supply = report["workstreams"]["Supply Chain & Logistics case study"]
    assert "Confirm data source authorization and permitted use" in supply["missing"]
    assert report["checks"][-1]["status"] == "SUPPLIED"


def test_final_review_state_requires_data_templates_and_owner_attestations():
    brief = complete_brief()
    brief["data_permission_confirmed"] = True
    brief["evidence_reviewed"] = True
    brief["first_author_confirmed"] = True
    brief["author_led_work_confirmed"] = True
    brief["references_verified"] = True
    brief["dual_entry_permission_confirmed"] = True
    brief["data_governance_reviewed"] = True
    brief["official_templates_confirmed"] = True
    # Complete only the fields required by the requested workstreams.
    report = build_readiness_report(
        brief,
        has_dataset=True,
        has_paper_template=True,
        has_abstract_template=True,
        has_poster_template=True,
    )
    assert report["status"] == "READY_FOR_FINAL_HUMAN_REVIEW"
    assert report["submission_ready"] is False

    without_template = build_readiness_report(
        brief,
        has_dataset=True,
        has_paper_template=True,
        has_abstract_template=True,
        has_poster_template=False,
    )
    assert without_template["status"] == "IN_PROGRESS"


def test_synthetic_data_is_explicitly_flagged_for_real_life_supply_chain_case():
    brief = complete_brief()
    brief["data_is_synthetic"] = True
    report = build_readiness_report(brief)
    supply = report["workstreams"]["Supply Chain & Logistics case study"]
    assert any("Real-world case data required" in item for item in supply["missing"])
    assert report["data_is_synthetic"] is True


def test_abstract_generation_uses_only_supplied_content():
    brief = complete_brief()
    text = build_abstract_text(brief)
    assert "Purpose:" in text
    assert "Results:" in text
    assert "[Insert actual computed findings" in text
    assert "invented p-value" not in text.lower()


def test_dataset_profile_contains_hash_and_no_raw_rows():
    frame = pd.DataFrame({"Demand":[10,20,30],"Site":["A","B","A"]})
    profile = dataset_profile(frame)
    assert profile["rows"] == 3
    assert profile["numeric_columns"] == ["Demand"]
    assert profile["duplicate_rows"] == 0
    assert len(profile["dataset_sha256"]) == 64
    assert profile["raw_dataset_included"] is False
    assert "A" not in json.dumps(profile["numeric_summary"])


def test_abstract_and_paper_docx_are_valid_and_include_project_content():
    brief = complete_brief()
    abstract = Document(io.BytesIO(build_abstract_docx(brief)))
    paper = Document(io.BytesIO(build_paper_docx(brief)))
    abstract_text = "\n".join(p.text for p in abstract.paragraphs)
    paper_text = "\n".join(p.text for p in paper.paragraphs)
    assert "Beyond Downtime" in abstract_text
    assert "Abstract" in abstract_text
    assert "Beyond Downtime" in paper_text
    assert "Literature Review" in paper_text
    assert "Results" in paper_text
    assert "References" in paper_text


def test_poster_is_one_editable_30_by_40_inch_slide():
    brief = complete_brief()
    series = pd.Series([10,20],index=["Baseline","Proposed"])
    presentation = Presentation(io.BytesIO(build_poster_pptx(brief,chart_series=series,chart_title="Demand")))
    assert len(presentation.slides) == 1
    assert round(presentation.slide_width / 914400,2) == 30.00
    assert round(presentation.slide_height / 914400,2) == 40.00
    text = "\n".join(shape.text for shape in presentation.slides[0].shapes if shape.has_text_frame)
    assert "Beyond Downtime" in text
    assert "Results" in text


def test_oral_deck_has_twelve_minute_paced_sections_and_nine_content_slides():
    presentation = Presentation(io.BytesIO(build_oral_presentation_pptx(complete_brief())))
    assert len(presentation.slides) == 10
    footers = [
        shape.text
        for slide in presentation.slides
        for shape in slide.shapes
        if shape.has_text_frame and "Total talk 12 min" in shape.text
    ]
    assert len(footers) == 9
    assert all("Q&A" in footer for footer in footers)


def test_qa_guide_and_bundle_are_complete_but_exclude_raw_dataset_rows():
    brief = complete_brief()
    qa = build_qa_guide(brief)
    assert "Claim → Evidence → Method" in qa
    assert "What is new compared" in qa
    frame = pd.DataFrame({"Demand":[10,20],"PrivateNote":["DO_NOT_EXPORT_ROW_A","DO_NOT_EXPORT_ROW_B"]})
    bundle = build_submission_bundle(brief,dataset=frame,chart_series=frame["Demand"])
    with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
        names = set(archive.namelist())
        assert {
            "abstract_draft.docx",
            "paper_draft.docx",
            "poster_30x40in_draft.pptx",
            "oral_presentation_12min_draft.pptx",
            "panel_qa_practice.md",
            "readiness_report.json",
            "research_brief.json",
            "dataset_profile.json",
            "README_REVIEW_BEFORE_SUBMISSION.txt",
        }.issubset(names)
        payloads = b"\n".join(archive.read(name) for name in names)
        assert b"DO_NOT_EXPORT_ROW_A" not in payloads
        assert b"DO_NOT_EXPORT_ROW_B" not in payloads
        readiness = json.loads(archive.read("readiness_report.json"))
        assert readiness["submission_ready"] is False



def test_priority_competitions_require_authorship_source_and_dual_entry_attestations():
    brief = complete_brief()
    report = build_readiness_report(
        brief, has_dataset=True, has_paper_template=True,
        has_abstract_template=True, has_poster_template=True,
    )
    research_missing = report["workstreams"]["Undergraduate Research presentation"]["missing"]
    paper_missing = report["workstreams"]["Undergraduate Student Paper"]["missing"]
    assert "Confirm the submitting author is listed first" in research_missing
    assert "Confirm the core research and manuscript are primarily the author's own work" in paper_missing
    assert "Check every reference against its original source" in paper_missing
    assert "Obtain organizer confirmation that this work may be entered in both priority competitions" in paper_missing
    assert report["submission_ready"] is False


def test_owner_and_study_are_both_included_in_research_session_scope():
    from shoir_research_deliverables import _research_deliverables_scope_token

    assert _research_deliverables_scope_token("account-a", "study-1") != _research_deliverables_scope_token("account-b", "study-1")
    assert _research_deliverables_scope_token("account-a", "study-1") != _research_deliverables_scope_token("account-a", "study-2")


def test_supply_chain_and_simul8_outputs_are_in_bundle_without_raw_dataset_rows():
    from shoir_research_deliverables import (
        build_simul8_support_checklist,
        build_simul8_video_outline,
        build_supply_chain_case_docx,
    )

    brief = complete_brief()
    case = Document(io.BytesIO(build_supply_chain_case_docx(brief)))
    case_text = "\n".join(p.text for p in case.paragraphs)
    assert "Supply Chain & Logistics Case Study" in case_text
    assert "Current-state baseline" in case_text
    assert "Improvement scenario" in case_text

    checklist = build_simul8_support_checklist(brief)
    outline = build_simul8_video_outline(brief)
    assert "all simulation modelling and analysis must use Simul8" in checklist
    assert "1 February 2027" in checklist
    assert "cannot replace Simul8" in checklist
    assert "0:00–0:30" in outline
    assert "not exceeding 5 minutes" in outline

    private_frame = pd.DataFrame({"Demand":[10,20],"PrivateNote":["DO_NOT_EXPORT_ROW_A","DO_NOT_EXPORT_ROW_B"]})
    bundle = build_submission_bundle(brief,dataset=private_frame)
    with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
        names = set(archive.namelist())
        assert {
            "supply_chain_case_study_draft.docx",
            "simul8_competition_handoff_checklist.md",
            "simul8_five_minute_video_outline.md",
        }.issubset(names)
        all_bytes = b"".join(archive.read(name) for name in names)
        assert b"DO_NOT_EXPORT_ROW_A" not in all_bytes
        assert b"DO_NOT_EXPORT_ROW_B" not in all_bytes
