"""Evidence-first research deliverables for the Shoir-IE Research AI workspace.

Outputs are editable drafts created only from owner-supplied content. This module
never invents findings, authenticates citations, or declares an entry submitted.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from collections.abc import Mapping
from typing import Any

import pandas as pd

FIELDS = {
    "title":"Project title","authors":"Authors","affiliation":"Affiliation",
    "contact":"Contact information","conference":"Conference or event",
    "research_question":"Research question","problem_statement":"Problem statement",
    "objectives":"Research objectives","background":"Background and motivation",
    "literature_review":"Literature review and research gap","data_source":"Data source and provenance",
    "data_collection":"Data collection and preprocessing","methodology":"Methodology and assumptions",
    "results":"Results supported by evidence","statistical_analysis":"Statistical analysis",
    "validation":"Research/model validation","discussion":"Discussion and implications",
    "conclusion":"Conclusion and recommendations","limitations":"Limitations and future work",
    "references":"References","abstract":"Abstract","case_context":"Supply-chain case context",
    "baseline_definition":"Current-state baseline","improvement_scenario":"Improvement scenario",
}
SECTIONS = (
    ("1. Introduction","background"),("2. Problem Statement and Objectives","problem_statement"),
    ("3. Literature Review","literature_review"),("4. Data and Methods","methodology"),
    ("5. Results","results"),("6. Statistical Analysis and Validation","statistical_analysis"),
    ("7. Discussion","discussion"),("8. Conclusions and Recommendations","conclusion"),
    ("9. Limitations and Future Work","limitations"),
)


def normalise_brief(payload: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, Mapping):
        raise TypeError("The research brief must be an object.")
    # Keep each authored section bounded so the full owner-scoped brief fits
    # inside the durable protocol-notes field without silent truncation.
    result = {key: str(payload.get(key) or "").strip()[:8000] for key in FIELDS}
    result.update({
        "project_type": str(payload.get("project_type") or "General industrial engineering research")[:160],
        "primary_endpoint": str(payload.get("primary_endpoint") or "")[:500],
        "keywords": str(payload.get("keywords") or "")[:1200],
        "data_is_synthetic": bool(payload.get("data_is_synthetic", False)),
        "data_permission_confirmed": bool(payload.get("data_permission_confirmed", False)),
        "evidence_reviewed": bool(payload.get("evidence_reviewed", False)),
        "first_author_confirmed": bool(payload.get("first_author_confirmed", False)),
        "author_led_work_confirmed": bool(payload.get("author_led_work_confirmed", False)),
        "references_verified": bool(payload.get("references_verified", False)),
        "dual_entry_permission_confirmed": bool(payload.get("dual_entry_permission_confirmed", False)),
        "data_governance_reviewed": bool(payload.get("data_governance_reviewed", False)),
        "official_templates_confirmed": bool(payload.get("official_templates_confirmed", False)),
    })
    encoded_size = len(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    if encoded_size > 190_000:
        raise ValueError("The research brief exceeds the 190 KB safe storage limit. Shorten the longest sections before saving.")
    return result


def _lines(value: str) -> list[str]:
    return [x.strip(" \t-*•") for x in str(value or "").splitlines() if x.strip(" \t-*•")]


def _looks_like_placeholder(value: str) -> bool:
    text = str(value or "")
    return bool(
        re.search(r"\[(?:insert|add|pending|replace|write|author|project title|conference|verified)\b", text, re.I)
        or re.search(r"\b(?:TODO|TBD|PLACEHOLDER)\b", text, re.I)
        or re.search(r"\bnot yet (?:entered|provided|available|verified)\b", text, re.I)
        or re.search(r"\b(?:to be confirmed|to be supplied|to be added|enter here|author name|your name|university name|institution name|conference name)\b", text, re.I)
        or ".invalid" in text.casefold()
    )


def build_abstract_text(payload: Mapping[str, Any]) -> str:
    b = normalise_brief(payload)
    if b["abstract"]:
        return b["abstract"]
    parts = []
    for label, key in (
        ("Purpose","objectives"),("Design/methodology","methodology"),("Data","data_source"),
        ("Results","results"),("Practical implications","discussion"),("Conclusion","conclusion"),
    ):
        if b[key]:
            parts.append(f"{label}: {b[key]}")
    return "\n\n".join(parts) or "[ABSTRACT NOT PROVIDED — complete the research brief first]"


def dataset_profile(frame: pd.DataFrame | None) -> dict[str, Any] | None:
    if frame is None or not isinstance(frame, pd.DataFrame) or frame.empty:
        return None
    df = frame.copy()
    df.columns = [str(c) for c in df.columns]
    numeric = df.select_dtypes(include="number")
    stats = numeric.describe().replace([float("inf"), float("-inf")], float("nan"))
    summary = {}
    for col in stats.columns:
        summary[str(col)] = {
            str(k): (None if pd.isna(v) else float(v)) for k, v in stats[col].items()
        }
    return {
        "rows":int(len(df)),"columns":int(len(df.columns)),
        "column_names":list(map(str,df.columns)),
        "duplicate_rows":int(df.duplicated().sum()),
        "missing_by_column":{str(k):int(v) for k,v in df.isna().sum().items()},
        "numeric_columns":list(map(str,numeric.columns)),
        "categorical_columns":list(map(str,df.select_dtypes(include=["object","category","string","bool"]).columns)),
        "numeric_summary":summary,
        "dataset_sha256":hashlib.sha256(df.to_csv(index=False).encode("utf-8")).hexdigest(),
        "raw_dataset_included":False,
    }


def build_readiness_report(
    payload: Mapping[str, Any], *, has_dataset: bool=False,
    has_paper_template: bool=False, has_abstract_template: bool=False,
    has_poster_template: bool=False,
) -> dict[str, Any]:
    """Audit completeness and owner attestations without certifying research."""
    b = normalise_brief(payload)
    refs = _lines(b["references"])
    paper_fields = [
        "title","authors","affiliation","research_question","problem_statement","objectives",
        "background","literature_review","data_source","data_collection","methodology","results",
        "statistical_analysis","validation","conclusion","limitations","references",
    ]
    presentation_fields = [
        "title","authors","research_question","objectives","methodology","results","validation","conclusion"
    ]
    poster_fields = [
        "title","authors","affiliation","contact","background","objectives","methodology","results","conclusion"
    ]

    def missing(fields):
        gaps = []
        for key in fields:
            value = b.get(key, "")
            if not value:
                gaps.append(FIELDS[key])
            elif _looks_like_placeholder(value):
                gaps.append(FIELDS[key] + " (placeholder text remains)")
        return gaps

    priority_attestations = [
        ("first_author_confirmed", "Confirm the submitting author is listed first"),
        ("author_led_work_confirmed", "Confirm the core research and manuscript are primarily the author's own work"),
        ("references_verified", "Check every reference against its original source"),
        ("data_governance_reviewed", "Review institutional ethics, privacy and data-governance requirements (or document why they do not apply)"),
        ("dual_entry_permission_confirmed", "Obtain organizer confirmation that this work may be entered in both priority competitions"),
    ]

    def priority_missing(fields):
        gaps = missing(fields)
        for key, label in priority_attestations:
            if not b[key]:
                gaps.append(label)
        return gaps

    workstreams = {
        "Undergraduate Research presentation": priority_missing(presentation_fields),
        "Undergraduate Student Paper": priority_missing(paper_fields),
        "Poster presentation": missing(poster_fields),
    }
    is_supply = "supply" in b["project_type"].casefold() or bool(b["case_context"])
    if is_supply:
        supply_fields = [
            "case_context","baseline_definition","improvement_scenario","data_source","data_collection",
            "methodology","results","statistical_analysis","validation","references",
        ]
        supply_gaps = missing(supply_fields)
        if b["data_is_synthetic"] or any(x in b["data_source"].casefold() for x in ("synthetic", "simulated")):
            supply_gaps.append("Real-world case data required; the source is marked synthetic/simulated")
        for key, label in (
            ("data_permission_confirmed", "Confirm data source authorization and permitted use"),
            ("data_governance_reviewed", "Review institutional ethics, privacy and data-governance requirements"),
            ("references_verified", "Check every reference against its original source"),
            ("evidence_reviewed", "Review each case claim against source data and model outputs"),
        ):
            if not b[key]:
                supply_gaps.append(label)
        workstreams["Supply Chain & Logistics case study"] = list(dict.fromkeys(supply_gaps))

    citation_hint = bool(refs) and all(
        re.search(r"\b(19|20)\d{2}\b|doi\.org|https?://", item, re.I)
        for item in refs
    )
    templates_attached = all((has_paper_template, has_abstract_template, has_poster_template))
    checks = [
        {"check":"Data source/provenance described","status":"REVIEW" if b["data_source"] else "MISSING"},
        {"check":"References entered","status":"PRESENT" if refs else "MISSING"},
        {"check":"Reference year/DOI/URL patterns (format hint only)","status":"PATTERN_FOUND_NOT_AUTHENTICATED" if citation_hint else "MISSING_OR_INCOMPLETE"},
        {"check":"References checked against originals (owner attestation)","status":"OWNER_ATTESTED" if b["references_verified"] else "NOT_CONFIRMED"},
        {"check":"Results entered by the project owner","status":"PRESENT" if b["results"] else "MISSING"},
        {"check":"Source-to-claim evidence reviewed (owner attestation)","status":"OWNER_ATTESTED" if b["evidence_reviewed"] else "NOT_CONFIRMED"},
        {"check":"Submitting author confirmed as first author","status":"OWNER_ATTESTED" if b["first_author_confirmed"] else "NOT_CONFIRMED"},
        {"check":"Core research and writing confirmed as author-led","status":"OWNER_ATTESTED" if b["author_led_work_confirmed"] else "NOT_CONFIRMED"},
        {"check":"Organizer confirmation for dual-category entry","status":"OWNER_ATTESTED — retain written confirmation" if b["dual_entry_permission_confirmed"] else "NOT_CONFIRMED"},
        {"check":"Ethics/privacy/data-governance requirements reviewed","status":"OWNER_ATTESTED" if b["data_governance_reviewed"] else "NOT_CONFIRMED"},
        {"check":"Data use permission checked","status":"OWNER_ATTESTED" if b["data_permission_confirmed"] else "NOT_CONFIRMED"},
        {"check":"Paper, abstract and poster template files attached","status":"ATTACHED — inspect versions" if templates_attached else "MISSING_OR_PARTIAL"},
        {"check":"Owner confirmed current official template versions","status":"OWNER_ATTESTED" if b["official_templates_confirmed"] else "NOT_CONFIRMED"},
        {"check":"Dataset supplied to this session","status":"SUPPLIED" if has_dataset else "NOT_SUPPLIED"},
    ]
    gaps = sum(len(items) for items in workstreams.values())
    critical = all((
        b["data_source"], b["methodology"], b["results"], b["validation"],
        refs, citation_hint, b["references_verified"], b["data_governance_reviewed"],
    ))
    owner_checks = all((
        b["evidence_reviewed"], b["data_permission_confirmed"],
        b["first_author_confirmed"], b["author_led_work_confirmed"],
        b["dual_entry_permission_confirmed"], b["official_templates_confirmed"],
    ))
    return {
        "status": "READY_FOR_FINAL_HUMAN_REVIEW" if gaps == 0 and critical and owner_checks and has_dataset and templates_attached else "IN_PROGRESS",
        "submission_ready": False,
        "note": (
            "This audit checks field completeness and records owner attestations only. It does not authenticate "
            "sources, verify permissions, certify methods/results, approve ethics, prove authorship, or confirm "
            "organizer acceptance. Keep the organizer's written dual-entry confirmation, obtain independent "
            "subject-matter review, inspect all official templates and follow the final submission instructions."
        ),
        "workstreams": {
            name: {"missing_count": len(items), "missing": items, "complete": not items}
            for name, items in workstreams.items()
        },
        "checks": checks,
        "reference_count": len(refs),
        "data_is_synthetic": b["data_is_synthetic"],
        "dataset_supplied": has_dataset,
        "templates_attached": templates_attached,
        "first_author_confirmed": b["first_author_confirmed"],
        "dual_entry_permission_confirmed": b["dual_entry_permission_confirmed"],
        "submission_ready_requires_human_and_organizer_acceptance": True,
    }


def _doc_base(template: bytes | None=None):
    from docx import Document
    doc = Document(io.BytesIO(template)) if template else Document()
    if template:
        from docx.oxml.ns import qn
        body = doc._element.body
        for child in list(body):
            if child.tag != qn("w:sectPr"):
                body.remove(child)
    return doc


def _doc_title(doc, b):
    p = doc.add_paragraph()
    p.style = "Title"
    p.alignment = 1
    p.add_run(b["title"] or "[PROJECT TITLE — REQUIRED]").bold = True
    for value in (b["authors"],b["affiliation"],b["contact"],b["conference"]):
        if value:
            q = doc.add_paragraph(value)
            q.alignment = 1


def build_abstract_docx(payload: Mapping[str, Any], template: bytes | None=None) -> bytes:
    doc = _doc_base(template)
    b = normalise_brief(payload)
    _doc_title(doc,b)
    doc.add_heading("Abstract",level=1)
    doc.add_paragraph(build_abstract_text(b))
    if b["keywords"]:
        p = doc.add_paragraph()
        p.add_run("Keywords: ").bold = True
        p.add_run(b["keywords"])
    out=io.BytesIO()
    doc.save(out)
    return out.getvalue()


def build_paper_docx(payload: Mapping[str, Any], template: bytes | None=None) -> bytes:
    doc = _doc_base(template)
    b = normalise_brief(payload)
    _doc_title(doc,b)
    doc.add_heading("Abstract",level=1)
    doc.add_paragraph(build_abstract_text(b))
    if b["keywords"]:
        p=doc.add_paragraph()
        p.add_run("Keywords: ").bold=True
        p.add_run(b["keywords"])
    for heading,key in SECTIONS:
        doc.add_heading(heading,level=1)
        content=b[key] or f"[PENDING: add {FIELDS[key]}; do not submit with this placeholder.]"
        for part in content.split("\n\n"):
            doc.add_paragraph(part.strip())
    doc.add_heading("References",level=1)
    refs=_lines(b["references"])
    if refs:
        for ref in refs:
            doc.add_paragraph(ref,style="List Number")
    else:
        doc.add_paragraph("[PENDING: add and verify all references. Do not invent citations.]")
    out=io.BytesIO()
    doc.save(out)
    return out.getvalue()


def _clear_slides(prs):
    for item in list(prs.slides._sldIdLst):
        prs.slides._sldIdLst.remove(item)


def _add_card(slide,title,body,x,y,w,h):
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR
    from pptx.util import Inches,Pt
    shape=slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    shape.fill.solid()
    shape.fill.fore_color.rgb=RGBColor(248,250,252)
    shape.line.color.rgb=RGBColor(203,213,225)
    tf=shape.text_frame
    tf.clear()
    tf.margin_left=Inches(.22); tf.margin_right=Inches(.22)
    tf.margin_top=Inches(.16); tf.margin_bottom=Inches(.12)
    tf.vertical_anchor=MSO_ANCHOR.TOP
    p=tf.paragraphs[0]
    r=p.add_run(); r.text=title.upper()
    r.font.name="Aptos Display"; r.font.size=Pt(20); r.font.bold=True
    r.font.color.rgb=RGBColor(15,76,92)
    for line in (body or "[ADD VERIFIED CONTENT]").splitlines():
        p=tf.add_paragraph()
        p.text=line
        p.font.name="Aptos"; p.font.size=Pt(14 if len(body or "")>1000 else 17)
        p.font.color.rgb=RGBColor(30,41,59)
        p.space_after=Pt(4)


def build_poster_pptx(
    payload: Mapping[str, Any], *, template: bytes | None=None,
    chart_series: pd.Series | None=None, chart_title: str="Exploratory dataset summary",
) -> bytes:
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import PP_ALIGN
    from pptx.dml.color import RGBColor
    from pptx.util import Inches,Pt
    b=normalise_brief(payload)
    prs=Presentation(io.BytesIO(template)) if template else Presentation()
    _clear_slides(prs)
    prs.slide_width=Inches(30); prs.slide_height=Inches(40)
    slide=prs.slides.add_slide(prs.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb=RGBColor(239,246,249)
    header=slide.shapes.add_shape(MSO_SHAPE.RECTANGLE,Inches(0),Inches(0),Inches(30),Inches(5.1))
    header.fill.solid(); header.fill.fore_color.rgb=RGBColor(12,53,69); header.line.fill.background()
    title=slide.shapes.add_textbox(Inches(.7),Inches(.55),Inches(28.6),Inches(2.1))
    title.text_frame.word_wrap=True
    p=title.text_frame.paragraphs[0]; p.alignment=PP_ALIGN.CENTER
    r=p.add_run(); r.text=b["title"] or "[PROJECT TITLE — REQUIRED]"
    r.font.name="Aptos Display"; r.font.size=Pt(36 if len(r.text)<90 else 29); r.font.bold=True; r.font.color.rgb=RGBColor(255,255,255)
    author=slide.shapes.add_textbox(Inches(.8),Inches(2.8),Inches(28.4),Inches(1.5))
    p=author.text_frame.paragraphs[0]; p.alignment=PP_ALIGN.CENTER
    r=p.add_run(); r.text=" | ".join(x for x in (b["authors"],b["affiliation"],b["contact"]) if x) or "[AUTHOR · AFFILIATION · CONTACT]"
    r.font.name="Aptos"; r.font.size=Pt(21); r.font.color.rgb=RGBColor(226,245,248)
    event=slide.shapes.add_textbox(Inches(.8),Inches(4.35),Inches(28.4),Inches(.5))
    event.text_frame.text=b["conference"] or "[CONFERENCE / EVENT]"
    event.text_frame.paragraphs[0].alignment=PP_ALIGN.CENTER
    event.text_frame.paragraphs[0].font.size=Pt(15)
    xs=(.55,10.25,19.95); cw=9.5
    _add_card(slide,"Overview & motivation",b["background"] or b["problem_statement"],xs[0],5.45,cw,5.7)
    _add_card(slide,"Objectives",b["objectives"],xs[0],11.45,cw,5.1)
    _add_card(slide,"Literature & research gap",b["literature_review"],xs[0],16.8,cw,8)
    _add_card(slide,"Data & methodology","\n\n".join(x for x in (b["data_source"],b["data_collection"],b["methodology"]) if x),xs[1],5.45,cw,8)
    _add_card(slide,"Supply-chain case / baseline","\n\n".join(x for x in (b["case_context"],b["baseline_definition"],b["improvement_scenario"]) if x),xs[1],13.75,cw,5.5)
    if isinstance(chart_series,pd.Series) and not chart_series.empty:
        cd=CategoryChartData()
        cd.categories=[str(x)[:32] for x in chart_series.index]
        cd.add_series("Value",[float(x) for x in chart_series.values])
        slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED,Inches(xs[1]+.2),Inches(19.55),Inches(cw-.4),Inches(5.4),cd)
        lab=slide.shapes.add_textbox(Inches(xs[1]+.25),Inches(19.25),Inches(cw-.5),Inches(.3))
        lab.text_frame.text=chart_title+" (descriptive only)"
        lab.text_frame.paragraphs[0].font.size=Pt(12)
    else:
        _add_card(slide,"Figure / chart","[ADD A CHART FROM VERIFIED RESULTS OR SELECT A NUMERIC DATASET COLUMN]",xs[1],19.55,cw,5.4)
    _add_card(slide,"Results",b["results"],xs[2],5.45,cw,8)
    _add_card(slide,"Statistical analysis & validation","\n\n".join(x for x in (b["statistical_analysis"],b["validation"]) if x),xs[2],13.75,cw,5.5)
    _add_card(slide,"Conclusions, implications & limitations","\n\n".join(x for x in (b["conclusion"],b["discussion"],b["limitations"]) if x),xs[2],19.55,cw,6)
    _add_card(slide,"Selected references","\n".join(_lines(b["references"])[:8]),xs[0],25.1,cw*2+.2,7)
    _add_card(slide,"Research integrity","Only verified findings are shown. Replace every placeholder, cite sources, check data permissions and inspect the organizer's template. This file is an editable draft.",xs[2],25.75,cw,6.35)
    footer=slide.shapes.add_textbox(Inches(.6),Inches(33),Inches(28.8),Inches(.5))
    footer.text_frame.text="Editable poster draft · 30 in wide × 40 in high · inspect before submission"
    footer.text_frame.paragraphs[0].alignment=PP_ALIGN.CENTER
    footer.text_frame.paragraphs[0].font.size=Pt(12)
    footer.text_frame.paragraphs[0].font.color.rgb=RGBColor(71,85,105)
    out=io.BytesIO(); prs.save(out); return out.getvalue()


def build_oral_presentation_pptx(payload: Mapping[str, Any]) -> bytes:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Inches,Pt
    b=normalise_brief(payload)
    prs=Presentation(); prs.slide_width=Inches(13.333); prs.slide_height=Inches(7.5)
    opening=prs.slides.add_slide(prs.slide_layouts[6])
    opening.background.fill.solid(); opening.background.fill.fore_color.rgb=RGBColor(12,53,69)
    title=opening.shapes.add_textbox(Inches(.8),Inches(1.45),Inches(11.7),Inches(2.1))
    title.text_frame.text=b["title"] or "[PROJECT TITLE — REQUIRED]"
    p=title.text_frame.paragraphs[0]; p.alignment=PP_ALIGN.CENTER; p.font.name="Aptos Display"; p.font.size=Pt(34); p.font.bold=True; p.font.color.rgb=RGBColor(255,255,255)
    author=opening.shapes.add_textbox(Inches(1),Inches(4),Inches(11.3),Inches(1.2))
    author.text_frame.text="\n".join(x for x in (b["authors"],b["affiliation"],b["conference"]) if x) or "[AUTHOR / AFFILIATION / EVENT]"
    for p in author.text_frame.paragraphs:
        p.alignment=PP_ALIGN.CENTER; p.font.size=Pt(20); p.font.color.rgb=RGBColor(226,245,248)
    timing=opening.shapes.add_textbox(Inches(1),Inches(6.4),Inches(11.3),Inches(.4))
    timing.text_frame.text="Target oral presentation: 12 minutes + 3 minutes Q&A"
    timing.text_frame.paragraphs[0].alignment=PP_ALIGN.CENTER
    timing.text_frame.paragraphs[0].font.size=Pt(14); timing.text_frame.paragraphs[0].font.color.rgb=RGBColor(203,232,238)
    content=[
      ("Research question & motivation",[b["background"],b["problem_statement"],b["research_question"]],"01:15"),
      ("Objectives & contribution",[b["objectives"],b["conclusion"]],"01:00"),
      ("Prior work & research gap",[b["literature_review"]],"01:15"),
      ("Data and provenance",[b["data_source"],b["data_collection"]],"01:15"),
      ("Methodology / model",[b["methodology"],b["baseline_definition"],b["improvement_scenario"]],"01:45"),
      ("Results and statistical evidence",[b["results"],b["statistical_analysis"]],"02:00"),
      ("Validation, uncertainty & limitations",[b["validation"],b["limitations"]],"01:30"),
      ("Implications and recommendations",[b["discussion"],b["conclusion"]],"01:15"),
      ("Conclusion",[b["conclusion"],"Questions and discussion"],"00:45"),
    ]
    for i,(heading,bullets,duration) in enumerate(content,1):
        slide=prs.slides.add_slide(prs.slide_layouts[6])
        slide.background.fill.solid(); slide.background.fill.fore_color.rgb=RGBColor(245,248,250)
        band=slide.shapes.add_shape(MSO_SHAPE.RECTANGLE,Inches(0),Inches(0),Inches(13.333),Inches(1.05))
        band.fill.solid(); band.fill.fore_color.rgb=RGBColor(12,53,69); band.line.fill.background()
        t=slide.shapes.add_textbox(Inches(.65),Inches(.2),Inches(12),Inches(.7)); t.text_frame.text=heading
        p=t.text_frame.paragraphs[0]; p.font.name="Aptos Display"; p.font.size=Pt(28); p.font.bold=True; p.font.color.rgb=RGBColor(255,255,255)
        box=slide.shapes.add_textbox(Inches(.85),Inches(1.45),Inches(11.7),Inches(5.15))
        box.text_frame.word_wrap=True
        values=[x for x in bullets if x] or ["[ADD VERIFIED CONTENT — do not present a placeholder as a finding]"]
        for j,value in enumerate(values[:4]):
            p=box.text_frame.paragraphs[0] if j==0 else box.text_frame.add_paragraph()
            p.text=value[:1800]; p.font.name="Aptos"; p.font.size=Pt(22 if len(values)<=3 else 18); p.font.color.rgb=RGBColor(30,41,59); p.space_after=Pt(20)
        foot=slide.shapes.add_textbox(Inches(.65),Inches(6.88),Inches(12),Inches(.3))
        foot.text_frame.text=f"{b['title'] or 'Research project'} · Slide {i}/9 · {duration} · Total talk 12 min + 3 min Q&A"
        foot.text_frame.paragraphs[0].font.size=Pt(9); foot.text_frame.paragraphs[0].alignment=PP_ALIGN.RIGHT
        foot.text_frame.paragraphs[0].font.color.rgb=RGBColor(100,116,139)
    out=io.BytesIO(); prs.save(out); return out.getvalue()


def build_qa_guide(payload: Mapping[str, Any]) -> str:
    b=normalise_brief(payload)
    questions=[
      "What precise problem are you solving, and why does it matter?",
      "What is your research question and how is success measured?",
      "What is new compared with the closest prior work?",
      "Where did the data come from, how was it collected, and what permissions apply?",
      "How did you check missing data, bias and representativeness?",
      "Why is this method appropriate versus a simpler alternative?",
      "What baseline and alternatives are compared under equivalent assumptions?",
      "Which result is strongest, and where can it be traced to source data?",
      "Which statistical test or validation method did you use, and why?",
      "What uncertainty or sensitivity could change your conclusion?",
      "What are the limitations and what would you do next?",
      "How would you implement this in a real operation and measure it?",
      "Can another analyst reproduce your result from the saved inputs and versions?",
      "Which statements are measured results, model outputs or recommendations?",
      "What evidence would make you change your conclusion?",
    ]
    return "\n".join([
      f"# Panel Q&A practice — {b['title'] or 'Research project'}","",
      "Answer using your own verified evidence. Never claim results that are not in the source data or analysis.","",
      "## Questions to rehearse",*[f"{i}. {q}" for i,q in enumerate(questions,1)],"",
      "## Answer structure","**Claim → Evidence → Method → Limitation → Implication.** Give the direct answer first, cite a figure/table or recorded run, state a relevant limitation, then explain the practical implication.","",
      "## Presenter checks","- Rehearse the required talk length and leave time for Q&A.","- Explain every axis, unit, assumption, statistical test and reference.","- Bring the source, cleaned dataset, method settings and output trace.","- Replace all placeholders before presenting.",
    ])



def build_supply_chain_case_docx(payload: Mapping[str, Any], template: bytes | None=None) -> bytes:
    """Create a focused case-study draft without inventing operational results."""
    doc = _doc_base(template)
    b = normalise_brief(payload)
    _doc_title(doc, b)
    doc.add_heading("Supply Chain & Logistics Case Study", level=1)
    sections = [
        ("1. Case context and motivation", b["case_context"] or b["background"]),
        ("2. Problem statement and measurable objectives", b["problem_statement"] + "\\n\\n" + b["objectives"]),
        ("3. Current-state baseline", b["baseline_definition"]),
        ("4. Data source, scope and preprocessing", b["data_source"] + "\\n\\n" + b["data_collection"]),
        ("5. Improvement scenario and operating assumptions", b["improvement_scenario"]),
        ("6. Methodology and model formulation", b["methodology"]),
        ("7. Numerical and graphical results", b["results"]),
        ("8. Statistical analysis and uncertainty", b["statistical_analysis"]),
        ("9. Verification and validation", b["validation"]),
        ("10. Discussion and practical implications", b["discussion"] + "\\n\\n" + b["conclusion"]),
        ("11. Limitations and future work", b["limitations"]),
    ]
    for heading, value in sections:
        doc.add_heading(heading, level=1)
        content = value.strip()
        doc.add_paragraph(content if content else f"[PENDING: add {heading.lower()} using traceable case evidence.]")
    doc.add_heading("References", level=1)
    references = _lines(b["references"])
    if references:
        for reference in references:
            doc.add_paragraph(reference, style="List Number")
    else:
        doc.add_paragraph("[PENDING: add and verify genuine references; do not invent citations.]")
    doc.add_heading("Case-data integrity", level=1)
    provenance = "SYNTHETIC / NOT VALID FOR REAL-LIFE CASE ACCEPTANCE" if b["data_is_synthetic"] else "OWNER-DESCRIBED; INDEPENDENT PROOF REQUIRED"
    doc.add_paragraph(f"Data provenance: {provenance}")
    doc.add_paragraph(f"Data permission owner-attested: {'Yes' if b['data_permission_confirmed'] else 'No / not confirmed'}")
    doc.add_paragraph(f"Governance review owner-attested: {'Yes' if b['data_governance_reviewed'] else 'No / not confirmed'}")
    doc.add_paragraph("This is a working draft. Confirm that the case is genuinely real-life, anonymize confidential details, obtain written permission, and reconcile every result to source records and model runs.")
    output = io.BytesIO()
    doc.save(output)
    return output.getvalue()


def build_simul8_support_checklist(payload: Mapping[str, Any]) -> str:
    """Create a native-Simul8 handoff checklist; no Simul8 model is fabricated."""
    b = normalise_brief(payload)
    title = b["title"] or "[PROJECT TITLE]"
    return "\\n".join([
        f"# Simul8 competition handoff — {title}",
        "",
        "**Mandatory tool boundary:** the official IEOM Malaysia 2027 Simulation Competition rules say all simulation modelling and analysis must use Simul8. Shoir-IE can support input-data preparation, experimental design, statistical analysis, independent checks and reporting; it cannot replace Simul8 or produce the required native Simul8 model files.",
        "",
        "## Published timeline (Malaysia time, GMT+8)",
        "- Team registration closes: 13 December 2026.",
        "- Official case description and final contest rules release: 21 December 2026.",
        "- Submission deadline: 1 February 2027.",
        "- Finalist announcement: mid-February 2027.",
        "- Finalist presentation: 23–25 March 2027; verify final venue details against the conference homepage.",
        "",
        "## Required handoff",
        "- [ ] Official case description and version recorded; final rules and team requirements checked.",
        "- [ ] Native Simul8 model/project file(s) and all supporting model files preserved.",
        "- [ ] Conceptual process map covers system boundary, entities, arrivals, routing, queues, resources, shifts and operating rules.",
        "- [ ] Input-data dictionary records units, source, time coverage, cleaning, missing-data treatment and distribution-fit rationale.",
        "- [ ] Run settings record warm-up, run length, replications, random seeds and confidence level.",
        "- [ ] Verification checks entity flow/conservation, routing, queue logic, resource schedules, event timing and model stability.",
        "- [ ] Validation compares model outputs with observed or approved reference evidence; calibration/holdout checks are documented where applicable.",
        "- [ ] Baseline and improvement scenarios use comparable assumptions and explicitly define response measures.",
        "- [ ] Results explain throughput, waiting time, utilization, WIP, service level, bottlenecks and uncertainty where relevant.",
        "- [ ] English report stays within the official maximum of 10 pages and follows the latest competition package.",
        "- [ ] English presentation video stays within 5 minutes and demonstrates the model, data, validation, scenarios and recommendation.",
        "",
        "## Shoir-IE support evidence",
        "- Keep a redacted source-data profile and SHA-256 fingerprint; do not put confidential raw data in public reports.",
        "- Use T060 only for the bounded supplier-to-site allocation/inventory analysis it actually models; it is not a discrete-event Simul8 model.",
        "- Preserve exported inputs, assumptions, independent calculations, analysis outputs and limitations beside the Simul8 project.",
        "",
        "**Do not mark this workstream complete until the official case has arrived, the native Simul8 model runs, the model has been independently verified/validated, and the required files/video have been inspected.**",
        "",
        "Official rules: https://ieomsociety.org/malaysia2027/simulation-competition/",
    ])


def build_simul8_video_outline(payload: Mapping[str, Any]) -> str:
    b = normalise_brief(payload)
    return "\\n".join([
        f"# Five-minute simulation video outline — {b['title'] or '[PROJECT TITLE]'}",
        "",
        "Draft structure only. Fill this with the actual official case and a screen recording of the native Simul8 model. Do not narrate hypothetical results as observed findings.",
        "",
        "| Time | Segment | Evidence to show |",
        "|---|---|---|",
        "| 0:00–0:30 | Problem and objective | Official case statement, problem boundary and measurable objective |",
        "| 0:30–1:10 | System and conceptual model | Process map, entities, resources, queues, routing and key assumptions |",
        "| 1:10–2:00 | Simul8 model walkthrough | Native model running; explain its logic and input data |",
        "| 2:00–2:50 | Verification and validation | Checks, observed/reference comparison and any calibration/holdout evidence |",
        "| 2:50–4:20 | Scenarios and results | Baseline vs alternatives, numerical outputs, variability and trade-offs |",
        "| 4:20–5:00 | Recommendation and conclusion | Recommended scenario, implementation conditions and main limitations |",
        "",
        "The official competition page specifies an English video not exceeding 5 minutes. Confirm the final case package for exact file and submission requirements.",
        "Official rules: https://ieomsociety.org/malaysia2027/simulation-competition/",
    ])


def build_submission_bundle(
    payload: Mapping[str, Any], *, dataset: pd.DataFrame | None=None,
    paper_template: bytes | None=None, abstract_template: bytes | None=None,
    poster_template: bytes | None=None, chart_series: pd.Series | None=None,
    chart_title: str="Exploratory dataset summary",
) -> bytes:
    b=normalise_brief(payload)
    readiness=build_readiness_report(
        b,has_dataset=dataset is not None and not dataset.empty,
        has_paper_template=bool(paper_template),has_abstract_template=bool(abstract_template),
        has_poster_template=bool(poster_template),
    )
    items={
      "abstract_draft.docx":build_abstract_docx(b,abstract_template),
      "paper_draft.docx":build_paper_docx(b,paper_template),
      "poster_30x40in_draft.pptx":build_poster_pptx(b,template=poster_template,chart_series=chart_series,chart_title=chart_title),
      "oral_presentation_12min_draft.pptx":build_oral_presentation_pptx(b),
      "panel_qa_practice.md":build_qa_guide(b).encode(),
      "readiness_report.json":json.dumps(readiness,indent=2,ensure_ascii=False).encode(),
      "research_brief.json":json.dumps(b,indent=2,ensure_ascii=False).encode(),
      "supply_chain_case_study_draft.docx":build_supply_chain_case_docx(b,paper_template),
      "simul8_competition_handoff_checklist.md":build_simul8_support_checklist(b).encode("utf-8"),
      "simul8_five_minute_video_outline.md":build_simul8_video_outline(b).encode("utf-8"),
      "README_REVIEW_BEFORE_SUBMISSION.txt":(
        "Editable academic draft bundle from Shoir-IE. Files are not submitted to the organizer. "
        "They are not organizer-approved unless the uploaded templates were used and the output inspected. "
        "Shoir-IE does not authenticate references, validate permissions or certify results. "
        "Replace every placeholder and obtain independent subject-matter and template review. "
        "Raw dataset records are deliberately excluded; only a summary profile and SHA-256 fingerprint are included.\n"
      ).encode(),
    }
    profile=dataset_profile(dataset)
    if profile is not None:
        items["dataset_profile.json"]=json.dumps(profile,indent=2,ensure_ascii=False).encode()
    output=io.BytesIO()
    with zipfile.ZipFile(output,"w",zipfile.ZIP_DEFLATED) as zf:
        for name,data in items.items():
            zf.writestr(name,data)
    return output.getvalue()


def _research_deliverables_scope_token(username: str, study_id: str) -> str:
    """Bind session-only editor state to both the signed-in owner and study."""
    owner = str(username or "").strip().casefold()
    study = str(study_id or "").strip()
    if not owner:
        raise ValueError("An authenticated research owner is required.")
    return hashlib.sha256((owner + "|" + study).encode("utf-8")).hexdigest()[:20]


def render_research_deliverables(
    tier: str, username: str, *, protocol: Mapping[str, Any] | None=None,
    dataset: pd.DataFrame | None=None, study_id: str | None=None,
) -> None:
    import streamlit as st
    from shoir_tier_capabilities import tier_allows
    if not tier_allows(tier,"Research Pack"):
        return
    from industrial_experience import create_research_protocol
    st.divider()
    st.markdown("## Research Project & Deliverables Studio")
    st.caption("One saved project brief feeds the abstract, paper, poster, oral presentation, Q&A guide and readiness audit. Results and sources remain owner-supplied.")
    loaded=dict(protocol or {})
    notes=str(loaded.get("protocol_notes") or "")
    saved={}
    try:
        data=json.loads(notes)
        if data.get("_shoir_deliverables_version")==1:
            saved=dict(data.get("brief") or {})
    except (ValueError,TypeError,AttributeError):
        pass
    scope_id=str(study_id or loaded.get("study_id") or "new").strip()
    scope_token=_research_deliverables_scope_token(username,scope_id)
    state_key="shoir_research_deliverable_brief_" + scope_token
    bundle_key="shoir_research_deliverables_bundle_" + scope_token
    bundle_hash_key="shoir_research_deliverables_sha256_" + scope_token
    if state_key not in st.session_state:
        initial=dict(saved)
        for key,source in (("title","title"),("research_question","research_question"),("objectives","objective"),("methodology","methodology"),("data_source","data_source")):
            if not initial.get(key):
                initial[key]=loaded.get(source,"")
        if not initial.get("title"):
            initial["title"]="Beyond Downtime"
        st.session_state[state_key]=normalise_brief(initial)
    brief=normalise_brief(st.session_state[state_key])
    types=["General industrial engineering research","Supply Chain & Logistics case study","Operations research / optimization study","Simulation or productivity study","Other applied engineering research"]
    with st.expander("Project brief — save and reuse across deliverables",expanded=not bool(brief["title"])):
        with st.form("shoir_research_deliverables_form_" + scope_token):
            title=st.text_input("Project title",brief["title"])
            ptype=st.selectbox("Project type",types,index=types.index(brief["project_type"]) if brief["project_type"] in types else 0)
            authors=st.text_input("Authors in intended order",brief["authors"])
            affiliation=st.text_input("Affiliation",brief["affiliation"])
            contact=st.text_input("Contact information",brief["contact"])
            conference=st.text_input("Conference / event",brief["conference"])
            question=st.text_area("Research question",brief["research_question"],height=75)
            problem=st.text_area("Problem statement",brief["problem_statement"],height=85)
            objectives=st.text_area("Measurable objectives",brief["objectives"],height=85)
            background=st.text_area("Background and motivation",brief["background"],height=85)
            literature=st.text_area("Literature review and research gap",brief["literature_review"],height=105)
            source=st.text_area("Data source, date coverage and provenance",brief["data_source"],height=85)
            collection=st.text_area("Collection, cleaning and preprocessing",brief["data_collection"],height=85)
            method=st.text_area("Methodology, model settings and assumptions",brief["methodology"],height=100)
            results=st.text_area("Results — measured/computed findings only",brief["results"],height=100)
            stats=st.text_area("Statistical analysis and uncertainty",brief["statistical_analysis"],height=85)
            validation=st.text_area("Validation and verification",brief["validation"],height=85)
            discussion=st.text_area("Discussion and practical implications",brief["discussion"],height=85)
            conclusion=st.text_area("Conclusion and recommendations",brief["conclusion"],height=85)
            limitations=st.text_area("Limitations and future work",brief["limitations"],height=75)
            references=st.text_area("References — one complete source per line",brief["references"],height=110)
            abstract=st.text_area("Abstract (optional; otherwise structured from your content)",brief["abstract"],height=100)
            keywords=st.text_input("Keywords",brief["keywords"])
            endpoint=st.text_input("Primary outcome / endpoint",brief["primary_endpoint"])
            st.markdown("#### Supply-chain case details")
            case=st.text_area("Case context (anonymize where appropriate)",brief["case_context"],height=70)
            baseline=st.text_area("Current-state baseline",brief["baseline_definition"],height=70)
            improvement=st.text_area("Proposed improvement scenario",brief["improvement_scenario"],height=70)
            synthetic=st.checkbox("Data is synthetic or simulated",brief["data_is_synthetic"])
            permission=st.checkbox("I checked source authorization and permitted data use",brief["data_permission_confirmed"])
            evidence=st.checkbox("I reviewed source-to-claim traceability; no result or citation is invented",brief["evidence_reviewed"])
            st.markdown("#### Competition authorship and integrity confirmations")
            first_author=st.checkbox("The submitting author will be listed first",brief["first_author_confirmed"])
            author_led=st.checkbox("The core research and manuscript are primarily the author's own work; outside help is limited to permitted editorial/advisory support",brief["author_led_work_confirmed"])
            references_verified=st.checkbox("I checked every reference against its original source (not just its DOI/URL format)",brief["references_verified"])
            data_governance=st.checkbox("I reviewed institutional ethics, privacy and data-governance requirements, or documented why they do not apply",brief["data_governance_reviewed"])
            dual_entry=st.checkbox("The organizer has confirmed that this research may be considered in both priority competitions; I will retain written confirmation",brief["dual_entry_permission_confirmed"])
            official_templates=st.checkbox("I confirmed the attached paper, abstract and poster files are the current official IEOM Malaysia 2027 templates",brief["official_templates_confirmed"])
            save=st.form_submit_button("Save project brief to Research AI",type="primary",width="stretch",key="shoir_deliverables_save")
        if save:
            updated=normalise_brief({
              "title":title,"project_type":ptype,"authors":authors,"affiliation":affiliation,"contact":contact,
              "conference":conference,"research_question":question,"problem_statement":problem,"objectives":objectives,
              "background":background,"literature_review":literature,"data_source":source,"data_collection":collection,
              "methodology":method,"results":results,"statistical_analysis":stats,"validation":validation,
              "discussion":discussion,"conclusion":conclusion,"limitations":limitations,"references":references,
              "abstract":abstract,"keywords":keywords,"primary_endpoint":endpoint,"case_context":case,
              "baseline_definition":baseline,"improvement_scenario":improvement,"data_is_synthetic":synthetic,
              "data_permission_confirmed":permission,"evidence_reviewed":evidence,
              "first_author_confirmed":first_author,"author_led_work_confirmed":author_led,
              "references_verified":references_verified,"dual_entry_permission_confirmed":dual_entry,
              "data_governance_reviewed":data_governance,"official_templates_confirmed":official_templates,
            })
            sid=str(study_id or loaded.get("study_id") or st.session_state.get("shoir_research_deliverable_study_id") or "").strip()
            if not sid:
                import uuid
                sid="STUDY-"+uuid.uuid4().hex[:12].upper()
            stored=dict(loaded)
            previous_notes=notes
            try:
                prior_note_payload=json.loads(notes)
                if prior_note_payload.get("_shoir_deliverables_version")==1:
                    previous_notes=str(prior_note_payload.get("previous_notes") or "")
            except (ValueError,TypeError,AttributeError):
                pass
            stored.update({
              "title":updated["title"],"objective":updated["objectives"],
              "research_question":updated["research_question"],
              "methodology":updated["methodology"] or loaded.get("methodology",""),
              "primary_domain":"Industrial Engineering and Operations Management",
              "primary_endpoint":updated["primary_endpoint"],"data_source":updated["data_source"],
              "protocol_notes":json.dumps({"_shoir_deliverables_version":1,"brief":updated,"previous_notes":previous_notes},ensure_ascii=False),
              "evidence_references":_lines(updated["references"]),
            })
            try:
                create_research_protocol(sid,stored,username)
                st.session_state[state_key]=updated
                st.session_state["shoir_research_deliverable_study_id"]=sid
                st.success(f"Research brief saved to the owner-scoped study record ({sid}).")
            except Exception as exc:
                st.error(f"Brief could not be saved: {type(exc).__name__}: {exc}")
    brief=normalise_brief(st.session_state.get(state_key,brief))
    report=build_readiness_report(
        brief,
        has_dataset=isinstance(dataset,pd.DataFrame) and not dataset.empty,
        has_paper_template=bool(st.session_state.get("shoir_deliverables_paper_template")),
        has_abstract_template=bool(st.session_state.get("shoir_deliverables_abstract_template")),
        has_poster_template=bool(st.session_state.get("shoir_deliverables_poster_template")),
    )
    c1,c2,c3=st.columns(3)
    c1.metric("Readiness",report["status"])
    c2.metric("References entered",report["reference_count"])
    c3.metric("Dataset rows in session",int(len(dataset)) if isinstance(dataset,pd.DataFrame) else 0)
    st.caption(report["note"])
    for name,item in report["workstreams"].items():
        label="Complete fields" if item["complete"] else f"{item['missing_count']} missing"
        with st.expander(f"{name} · {label}",expanded=not item["complete"]):
            if item["missing"]:
                for gap in item["missing"]:
                    st.write(f"• {gap}")
            else:
                st.success("Required fields are present; independent evidence and format review remain.")
    st.dataframe(pd.DataFrame(report["checks"]),hide_index=True,width="stretch")
    if "supply chain" in brief["project_type"].casefold() or brief["case_context"]:
        st.markdown("### Supply-chain case workflow")
        st.info("Use traceable case data. Record the baseline, supplier/site capacities, period demand, route availability, inventory policy, shortages and independent validation.")
        try:
            from shoir_tool_registry import tier_allows_tool
            allowed=tier_allows_tool(tier,"T060")
        except Exception:
            allowed=False
        if st.button("Open Supply Chain Network Planner (T060)",disabled=not allowed,key="shoir_research_open_t060"):
            st.session_state["shoir_100_tool_query"]=""
            st.session_state["shoir_100_tool_workbench"]="All workbenches"
            st.session_state["shoir_100_tool_status"]="All statuses"
            st.session_state["shoir_expand_target_directory"]=True
            st.session_state["shoir_100_tool_inspector"]="T060 · Supply Chain Network Planner"
            st.switch_page("pages/Industrial_Engineering_Workbench.py")
        if not allowed:
            st.caption("The network planner requires Enterprise entitlement.")
    with st.expander("Official IEOM Malaysia 2027 rules, templates and deadlines",expanded=True):
        st.markdown(
            "- [Conference homepage, submission link and current templates](https://ieomsociety.org/malaysia2027/)\n"
            "- [Paper template (.docx)](https://docs.google.com/document/d/1-8tOdNTtw1aGXlby6W294OzSSRPTCGQO/edit?ouid=102543267666412053935&rtpof=true&sd=true&usp=sharing)\n"
            "- [Abstract template (.docx)](https://docs.google.com/document/d/1CG1z-0RxlLbdTokbetL0rRWM0s9TPu48/edit?ouid=102543267666412053935&rtpof=true&sd=true&usp=sharing)\n"
            "- [Poster template (.pptx)](https://docs.google.com/presentation/d/1AhZE6OsrcpA39Rd8_2SbgFF7GPN5QSGC/edit?ouid=102543267666412053935&rtpof=true&sd=true&usp=sharing)\n"
            "- [Undergraduate Research rules](https://ieomsociety.org/malaysia2027/undergraduate-research-competition/) · "
            "[Undergraduate Student Paper rules](https://ieomsociety.org/malaysia2027/undergraduate-paper-competition/)\n"
            "- [Supply Chain & Logistics rules](https://ieomsociety.org/malaysia2027/supply-chain-competition/) · "
            "[Poster rules](https://ieomsociety.org/malaysia2027/poster-competition/)"
        )
        st.caption("Published dates: paper/abstract submission 30 Dec 2026; conference registration 30 Jan 2027; final revised paper/abstract 15 Mar 2027; conference 23–25 Mar 2027. Re-check the organizer's page before acting.")
        st.warning(
            "The two priority competitions have separate pages. The published pages do not clearly state whether the same research may be entered in both. "
            "Obtain written organizer confirmation before submitting the same work twice; do not treat the owner checkbox as proof."
        )
        st.markdown("Upload the current official DOCX/PPTX templates below. Inspect the exported files before using them.")
        st.markdown("The poster canvas is 30 inches wide × 40 inches high. The oral deck is paced for 12 minutes plus 3 minutes Q&A.")
    with st.expander("Build editable files",expanded=True):
        paper_file=st.file_uploader("Paper template (.docx, optional)",type=["docx"],key="shoir_deliverables_paper_template")
        abstract_file=st.file_uploader("Abstract template (.docx, optional)",type=["docx"],key="shoir_deliverables_abstract_template")
        poster_file=st.file_uploader("Poster template (.pptx, optional)",type=["pptx"],key="shoir_deliverables_poster_template")
        series=None
        chart_title="Exploratory dataset summary"
        if isinstance(dataset,pd.DataFrame) and not dataset.empty:
            nums=list(map(str,dataset.select_dtypes(include="number").columns))
            cats=list(map(str,dataset.select_dtypes(include=["object","category","string"]).columns))
            if nums:
                field=st.selectbox("Descriptive poster chart — numeric field",nums,key="shoir_deliverables_chart_value")
                group=st.selectbox("Group by (optional)",["None"]+cats,key="shoir_deliverables_chart_group")
                try:
                    series=dataset.groupby(group,dropna=False)[field].mean().head(8) if group!="None" else dataset[field].head(8)
                    if group=="None":
                        series.index=[f"Row {i+1}" for i in range(len(series))]
                    chart_title=f"Mean {field}" if group!="None" else f"{field} (first eight rows)"
                    st.caption("Descriptive chart only. Confirm units, subgroup definitions and interpretation before presenting it as a finding.")
                except Exception as exc:
                    st.warning(f"Could not prepare descriptive chart: {exc}")
        if st.button("Generate research deliverables bundle",type="primary",width="stretch",key="shoir_deliverables_build"):
            try:
                bundle=build_submission_bundle(
                    brief,
                    dataset=dataset,
                    paper_template=paper_file.getvalue() if paper_file else None,
                    abstract_template=abstract_file.getvalue() if abstract_file else None,
                    poster_template=poster_file.getvalue() if poster_file else None,
                    chart_series=series,chart_title=chart_title,
                )
                st.session_state[bundle_key]=bundle
                st.session_state[bundle_hash_key]=hashlib.sha256(bundle).hexdigest()
            except Exception as exc:
                st.error(f"Draft bundle failed safely: {type(exc).__name__}: {exc}")
        bundle=st.session_state.get(bundle_key)
        if isinstance(bundle,bytes) and bundle:
            st.download_button("Download complete research deliverables (.zip)",bundle,"shoir_research_deliverables_draft.zip","application/zip",width="stretch",key="shoir_deliverables_download")
            st.caption(f"Bundle SHA-256: {st.session_state.get(bundle_hash_key,'')}")
            st.warning("These are drafts. Replace placeholders and complete supervisor/domain review, citation checks, data-permission review and organizer-template inspection before submission.")
