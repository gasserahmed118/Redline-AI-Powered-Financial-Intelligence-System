"""Deterministic PDF design system aligned to design_reference/report_reference.pdf.

The OpenRouter model writes ReportDocument content. This renderer owns layout:
landscape 1440×810 canvas, cream field, framed grid, L-corners, geometric triangles,
serif hierarchy, outlined display titles, and one-topic pages.
"""

from __future__ import annotations

import re
from datetime import datetime
from io import BytesIO
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.platypus import (
    Frame,
    KeepTogether,
    PageTemplate,
    BaseDocTemplate,
    NextPageTemplate,
    PageBreak,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    Flowable,
)

from app.schemas.report_document import ReportDocument
from app.services.report_assembly import report_from_briefing

PAGE = (1440, 810)
PAPER = colors.HexColor("#f3eee6")
INK = colors.HexColor("#111111")
CHARCOAL = colors.HexColor("#2c2c2c")
MID = colors.HexColor("#6a6a6a")
RULE = colors.HexColor("#c8c2b8")
SOFT = colors.HexColor("#ebe4d8")
CARD = colors.HexColor("#fffaf2")
BANNER = colors.HexColor("#2f2f2f")

FORBIDDEN_PATTERNS = [
    re.compile(r"evidence:[a-z0-9\-]+", re.I),
    re.compile(r"\bedgar_html\b", re.I),
    re.compile(r"\bsection_fallback\b", re.I),
    re.compile(r"```"),
    re.compile(r"\{\s*\"[^\"]+\"\s*:"),
    re.compile(r"@@"),
    re.compile(r"\ballowed_source_ids\b", re.I),
    re.compile(r"\bfiling-[a-z0-9\-]{8,}", re.I),
    re.compile(r"\bkpi-prior-[a-z0-9\-]+", re.I),
    re.compile(r"\bkpi-cur-[a-z0-9\-]+", re.I),
    re.compile(r"\breturn_schema\b", re.I),
    re.compile(r"\bInference\s*[·]\s*verified\b", re.I),
]


def _register_fonts() -> tuple[str, str, str]:
    serif_pairs = [
        ("Georgia", r"C:\Windows\Fonts\georgia.ttf", "Georgia-Bold", r"C:\Windows\Fonts\georgiab.ttf"),
        ("TimesNewRoman", r"C:\Windows\Fonts\times.ttf", "TimesNewRoman-Bold", r"C:\Windows\Fonts\timesbd.ttf"),
    ]
    sans_pairs = [
        ("SegoeUI", r"C:\Windows\Fonts\segoeui.ttf"),
        ("Calibri", r"C:\Windows\Fonts\calibri.ttf"),
        ("Arial", r"C:\Windows\Fonts\arial.ttf"),
    ]
    serif, serif_bold = "Times-Roman", "Times-Bold"
    for regular_name, regular_path, bold_name, bold_path in serif_pairs:
        try:
            pdfmetrics.registerFont(TTFont(regular_name, regular_path))
            pdfmetrics.registerFont(TTFont(bold_name, bold_path))
            serif, serif_bold = regular_name, bold_name
            break
        except Exception:
            continue
    sans = "Helvetica"
    for name, path in sans_pairs:
        try:
            pdfmetrics.registerFont(TTFont(name, path))
            sans = name
            break
        except Exception:
            continue
    return serif, serif_bold, sans


def _styles() -> dict[str, ParagraphStyle]:
    serif, serif_bold, sans = _register_fonts()
    base = getSampleStyleSheet()
    return {
        "kicker": ParagraphStyle(
            "kicker", parent=base["Normal"], fontName=sans, fontSize=10,
            textColor=MID, leading=13, spaceAfter=6, tracking=2,
        ),
        "coverTitle": ParagraphStyle(
            "coverTitle", parent=base["Normal"], fontName=serif_bold, fontSize=42,
            textColor=INK, leading=48, alignment=TA_RIGHT, spaceAfter=8,
        ),
        "pageTitle": ParagraphStyle(
            "pageTitle", parent=base["Normal"], fontName=serif_bold, fontSize=26,
            textColor=INK, leading=30, spaceAfter=10,
        ),
        "h2": ParagraphStyle(
            "h2", parent=base["Heading2"], fontName=serif_bold, fontSize=13,
            textColor=INK, spaceBefore=2, spaceAfter=4, keepWithNext=True,
        ),
        "body": ParagraphStyle(
            "body", parent=base["Normal"], fontName=serif, fontSize=12,
            textColor=INK, leading=17, spaceAfter=4, alignment=TA_JUSTIFY,
        ),
        "quote": ParagraphStyle(
            "quote", parent=base["Normal"], fontName=serif, fontSize=11,
            textColor=CHARCOAL, leading=15, leftIndent=6, spaceBefore=1, spaceAfter=4,
        ),
        "small": ParagraphStyle(
            "small", parent=base["Normal"], fontName=sans, fontSize=9.5,
            textColor=MID, leading=13, spaceAfter=2,
        ),
        "table": ParagraphStyle(
            "table", parent=base["Normal"], fontName=sans, fontSize=9.5,
            textColor=INK, leading=12,
        ),
        "meta": ParagraphStyle(
            "meta", parent=base["Normal"], fontName=serif, fontSize=12,
            textColor=colors.white, leading=16, alignment=TA_RIGHT,
        ),
        "tocNum": ParagraphStyle(
            "tocNum", parent=base["Normal"], fontName=serif_bold, fontSize=12,
            textColor=INK, leading=16, alignment=TA_CENTER,
        ),
        "tocItem": ParagraphStyle(
            "tocItem", parent=base["Normal"], fontName=serif, fontSize=13,
            textColor=INK, leading=18,
        ),
        "center": ParagraphStyle(
            "center", parent=base["Normal"], fontName=serif, fontSize=11,
            textColor=MID, alignment=TA_CENTER, leading=16,
        ),
        "right": ParagraphStyle(
            "right", parent=base["Normal"], fontName=sans, fontSize=9,
            textColor=MID, alignment=TA_RIGHT,
        ),
        "cardMetric": ParagraphStyle(
            "cardMetric", parent=base["Normal"], fontName=sans, fontSize=9,
            textColor=MID, leading=12,
        ),
        "cardValue": ParagraphStyle(
            "cardValue", parent=base["Normal"], fontName=serif_bold, fontSize=18,
            textColor=INK, leading=22,
        ),
        "banner": ParagraphStyle(
            "banner", parent=base["Normal"], fontName=serif, fontSize=13,
            textColor=colors.white, leading=16, alignment=TA_RIGHT,
        ),
    }


_ROLE_DISPLAY = {
    "current": "Current filing",
    "comparable": "Prior comparable",
    "contextual": "Reference material",
    "federal_register": "Federal Register",
    "other": "Source",
}

_AUDIENCE_FRIENDLY = {
    "FP&A": "Corporate Finance",
    "CFO": "Chief Financial Officer",
    "IR": "Equity Analyst",
    "Legal": "Legal Counsel",
    "Compliance": "Risk & Compliance",
    "Investor Relations": "Equity Analyst",
}

_CATEGORY_FRIENDLY = {
    "risk_factor": "Risk factor",
    "material_event": "Material event",
    "modified": "Language modified",
    "added": "Language added",
    "removed": "Language removed",
}


def _friendly_category(cat: str | None) -> str:
    if not cat:
        return ""
    return _CATEGORY_FRIENDLY.get(cat, cat.replace("_", " ").title())


def _friendly_audience(roles: list[str]) -> list[str]:
    return [_AUDIENCE_FRIENDLY.get(r, r) for r in roles]


def _friendly_role(role: str) -> str:
    return _ROLE_DISPLAY.get(role, role.replace("_", " ").title())


def _esc(text: str) -> str:
    cleaned = text or ""
    for pattern in FORBIDDEN_PATTERNS:
        cleaned = pattern.sub("", cleaned)
    cleaned = cleaned.replace("#", "").replace("*", "")
    return (
        cleaned.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _friendly_date(value: str | None) -> str:
    if not value:
        return "—"
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.strftime("%b %d, %Y")
    except Exception:
        raw = str(value)
        if re.match(r"^\d{4}-\d{2}-\d{2}", raw):
            try:
                return datetime.strptime(raw[:10], "%Y-%m-%d").strftime("%b %d, %Y")
            except Exception:
                return raw
        return raw


def _draw_paper(c: pdfcanvas.Canvas) -> None:
    c.setFillColor(PAPER)
    c.rect(0, 0, PAGE[0], PAGE[1], fill=1, stroke=0)
    # Subtle fiber-like hatch.
    c.setStrokeColor(colors.Color(0, 0, 0, alpha=0.03))
    c.setLineWidth(0.3)
    for x in range(0, int(PAGE[0]), 18):
        c.line(x, 0, x + 40, PAGE[1])


def _draw_frame(c: pdfcanvas.Canvas, inset: float = 36) -> None:
    c.setStrokeColor(INK)
    c.setLineWidth(1.1)
    c.rect(inset, inset, PAGE[0] - 2 * inset, PAGE[1] - 2 * inset, fill=0, stroke=1)


def _draw_l_corners(c: pdfcanvas.Canvas, *, cover: bool = False) -> None:
    thick = 14
    arm = 92
    c.setFillColor(CHARCOAL)
    # Top-left L
    c.rect(22, PAGE[1] - 22 - arm, thick, arm, fill=1, stroke=0)
    c.rect(22, PAGE[1] - 22 - thick, arm, thick, fill=1, stroke=0)
    # Bottom-right L
    c.setFillColor(colors.HexColor("#8a8a8a") if cover else CHARCOAL)
    c.rect(PAGE[0] - 22 - thick, 22, thick, arm, fill=1, stroke=0)
    c.rect(PAGE[0] - 22 - arm, 22, arm, thick, fill=1, stroke=0)


def _draw_triangle(c: pdfcanvas.Canvas, kind: str) -> None:
    c.setFillColor(INK)
    p = c.beginPath()
    if kind == "cover":
        p.moveTo(0, 0)
        p.lineTo(420, 0)
        p.lineTo(0, 280)
        p.close()
        c.drawPath(p, fill=1, stroke=0)
        c.setFillColor(CHARCOAL)
        p2 = c.beginPath()
        p2.moveTo(0, 0)
        p2.lineTo(230, 0)
        p2.lineTo(0, 160)
        p2.close()
        c.drawPath(p2, fill=1, stroke=0)
    elif kind == "overview":
        p.moveTo(PAGE[0], PAGE[1])
        p.lineTo(PAGE[0] - 360, PAGE[1])
        p.lineTo(PAGE[0], PAGE[1] - 240)
        p.close()
        c.drawPath(p, fill=1, stroke=0)
    else:
        p.moveTo(PAGE[0], 0)
        p.lineTo(PAGE[0], 70)
        p.lineTo(PAGE[0] - 70, 0)
        p.close()
        c.drawPath(p, fill=1, stroke=0)


def _draw_outlined_title(c: pdfcanvas.Canvas, text: str, x: float, y: float, size: int = 48) -> None:
    c.setFont("Times-Bold", size)
    c.setFillColor(colors.white)
    c.setStrokeColor(INK)
    c.setLineWidth(1.4)
    try:
        c.setFillColor(colors.white)
        # Fake outline by drawing offset strokes.
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, 1)):
            c.setFillColor(INK)
            c.drawRightString(x + dx, y + dy, text)
        c.setFillColor(colors.white)
        c.drawRightString(x, y, text)
        c.setFillColor(INK)
        c.setLineWidth(0.6)
        c.drawRightString(x, y, text)
    except Exception:
        c.setFillColor(INK)
        c.drawRightString(x, y, text)


class _Chrome:
    def __init__(self, kind: str, footer: str, page_label: str = "") -> None:
        self.kind = kind
        self.footer = footer
        self.page_label = page_label

    def __call__(self, canvas: pdfcanvas.Canvas, doc) -> None:  # noqa: ANN001
        canvas.saveState()
        _draw_paper(canvas)
        if self.kind == "cover":
            _draw_triangle(canvas, "cover")
            _draw_frame(canvas, 48)
            _draw_l_corners(canvas, cover=True)
            canvas.setFillColor(INK)
            canvas.setFont("Times-Bold", 12)
            canvas.drawString(70, PAGE[1] - 78, "REDLINE")
            canvas.setFont("Times-Roman", 9)
            canvas.setFillColor(MID)
            canvas.drawString(70, PAGE[1] - 92, "Filing intelligence")
        elif self.kind == "overview":
            _draw_triangle(canvas, "overview")
            _draw_frame(canvas, 42)
            _draw_l_corners(canvas)
            _draw_outlined_title(canvas, "OVERVIEW", PAGE[0] - 70, 58, 36)
        else:
            _draw_triangle(canvas, "content")
            _draw_frame(canvas, 42)
            _draw_l_corners(canvas)
            canvas.setFillColor(MID)
            canvas.setFont("Helvetica", 8)
            canvas.drawString(58, 48, self.footer)
            canvas.drawRightString(PAGE[0] - 58, 48, f"{doc.page:02d}")
            if self.page_label:
                canvas.setFillColor(INK)
                canvas.setFont("Times-Bold", 9)
                canvas.drawString(58, PAGE[1] - 58, self.page_label.upper())
        canvas.restoreState()


def _card(inner: list[Any], width: float) -> Table:
    table = Table([[inner]], colWidths=[width])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), CARD),
                ("BOX", (0, 0), (-1, -1), 0.7, INK),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    return table


class Banner(Flowable):
    def __init__(self, text: str, width: float) -> None:
        super().__init__()
        self.text = text
        self.width = width
        self.height = 36

    def draw(self) -> None:
        self.canv.setFillColor(BANNER)
        self.canv.rect(0, 0, self.width, self.height, fill=1, stroke=0)
        self.canv.setFillColor(colors.white)
        self.canv.setFont("Times-Italic", 12)
        self.canv.drawRightString(self.width - 16, 12, self.text)


def build_report_pdf(briefing: dict[str, Any], run: dict[str, Any] | None = None) -> bytes:
    styles = _styles()
    run = run or {}
    doc_model: ReportDocument = report_from_briefing(briefing, run)
    meta = doc_model.meta
    buffer = BytesIO()
    frame_content = Frame(70, 70, PAGE[0] - 140, PAGE[1] - 150, id="content", showBoundary=0)
    frame_cover = Frame(520, 210, 850, 430, id="cover", showBoundary=0)
    frame_overview = Frame(80, 110, PAGE[0] - 160, PAGE[1] - 210, id="overview", showBoundary=0)

    footer = f"{meta.ticker}  ·  {meta.analysis_title}  ·  Confidential review aid"
    templates = [
        PageTemplate(id="cover", frames=[frame_cover], onPage=_Chrome("cover", footer)),
        PageTemplate(id="overview", frames=[frame_overview], onPage=_Chrome("overview", footer)),
        PageTemplate(id="content", frames=[frame_content], onPage=_Chrome("content", footer)),
    ]
    doc = BaseDocTemplate(
        buffer,
        pagesize=PAGE,
        pageTemplates=templates,
        title=f"{meta.analysis_title} · {meta.ticker}",
        author="Redline",
    )
    story: list[Any] = []
    width = PAGE[0] - 140

    # Cover
    story.append(Paragraph(meta.analysis_title.upper(), styles["coverTitle"]))
    story.append(Spacer(1, 8))
    story.append(
        Banner(
            f"Prepared for {meta.company_name}  ·  {meta.ticker}  ·  CIK {meta.cik}",
            850,
        )
    )
    story.append(Spacer(1, 18))
    kind = "Live analysis" if meta.analysis_kind == "live" else "Sample analysis"
    story.append(
        Paragraph(
            f"{kind}  ·  Comparison: {_esc(meta.comparison_mode.replace('_', ' '))}  ·  "
            f"{_esc(_friendly_date(meta.generated_at))}",
            styles["small"],
        )
    )

    # Overview / TOC
    story.append(NextPageTemplate("overview"))
    story.append(PageBreak())
    outline = doc_model.page_outline or ["Cover", "Overview", "Executive summary", "Source appendix"]
    left = outline[: (len(outline) + 1) // 2]
    right = outline[(len(outline) + 1) // 2 :]
    toc_rows = []
    for idx in range(max(len(left), len(right))):
        def cell(items: list[str], i: int) -> list[Any]:
            if i >= len(items):
                return [Paragraph("", styles["tocItem"])]
            n = f"{i + 1 + (0 if items is left else len(left)):02d}"
            return [
                Paragraph(n, styles["tocNum"]),
                Paragraph(f"<i>{_esc(items[i])}</i>", styles["tocItem"]),
            ]
        # simpler two-column numbered list
    toc_data = []
    pairs = list(zip(left + [""] * (len(right) - len(left)), right + [""] * (len(left) - len(right))))
    for i, (a, b) in enumerate(pairs):
        left_n = f"{i + 1:02d}"
        right_n = f"{i + 1 + len(left):02d}" if b else ""
        toc_data.append(
            [
                Paragraph(left_n if a else "", styles["tocNum"]),
                Paragraph(f"<i>{_esc(a)}</i>" if a else "", styles["tocItem"]),
                Paragraph(right_n if b else "", styles["tocNum"]),
                Paragraph(f"<i>{_esc(b)}</i>" if b else "", styles["tocItem"]),
            ]
        )
    toc = Table(toc_data, colWidths=[0.7 * inch, 5.4 * inch, 0.7 * inch, 5.4 * inch])
    toc.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LINEBELOW", (1, 0), (1, -1), 0.4, RULE),
                ("LINEBELOW", (3, 0), (3, -1), 0.4, RULE),
                ("TOPPADDING", (0, 0), (-1, -1), 10),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
                ("BOX", (0, 0), (0, -1), 0.6, INK),
                ("BOX", (2, 0), (2, -1), 0.6, INK),
                ("BACKGROUND", (0, 0), (0, -1), SOFT),
                ("BACKGROUND", (2, 0), (2, -1), SOFT),
            ]
        )
    )
    story.append(toc)

    story.append(NextPageTemplate("content"))
    story.append(PageBreak())

    # Executive summary — keep coverage notes on the same page (avoid one-card pages).
    story.append(Paragraph("EXECUTIVE SUMMARY", styles["pageTitle"]))
    story.append(_card([Paragraph(_esc(doc_model.executive_summary), styles["body"])], width))
    if doc_model.coverage_notes:
        story.append(Spacer(1, 8))
        story.append(_card([Paragraph(_esc(n), styles["body"]) for n in doc_model.coverage_notes], width))
    story.append(Spacer(1, 6))
    story.append(
        Paragraph(
            "Verification legend: Verified source fact = language or tagged amount taken from a cited filing. "
            "Source-supported inference = analyst interpretation grounded in those sources (not itself a verified fact). "
            "Why it matters is always interpretation.",
            styles["small"],
        )
    )

    task = meta.analysis_type

    # KPI page — earnings / executive only
    if task in {"earnings_kpi", "executive_brief"} and doc_model.kpi_comparisons:
        story.append(Spacer(1, 14))
        story.append(Paragraph("KPI COMPARISON", styles["pageTitle"]))
        story.append(
            Paragraph(
                "Verified tagged facts only. Current and prior values use matching fiscal context and equal duration. "
                "Missing comparables are left blank — they are not estimated.",
                styles["small"],
            )
        )
        cards = []
        for row in doc_model.kpi_comparisons[:6]:
            cards.append(
                [
                    Paragraph(_esc(row.metric), styles["cardMetric"]),
                    Paragraph(_esc(row.current_display), styles["cardValue"]),
                    Paragraph(_esc(row.current_period_label), styles["small"]),
                    Paragraph(
                        f"Prior comparable: {_esc(row.prior_display)}  ·  {_esc(row.prior_period_label)}"
                        if row.comparable
                        else "Comparable not established",
                        styles["small"],
                    ),
                    Paragraph(
                        f"{_esc(row.delta_display)}  ({_esc(row.pct_change_display)})"
                        if row.comparable
                        else "—",
                        styles["small"],
                    ),
                ]
            )
        grid = []
        row_acc: list[Any] = []
        for card in cards:
            row_acc.append(_card(card, (width - 12) / 2))
            if len(row_acc) == 2:
                grid.append(row_acc)
                row_acc = []
        if row_acc:
            row_acc.append(Spacer((width - 12) / 2, 1))
            grid.append(row_acc)
        for pair in grid:
            table = Table([pair], colWidths=[(width - 12) / 2, (width - 12) / 2])
            table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (0, 0), 6)]))
            story.append(table)
            story.append(Spacer(1, 6))

    # Findings — task scoped; start new page only when KPIs already filled this page.
    findings = doc_model.findings
    if findings:
        if task in {"earnings_kpi", "executive_brief"} and doc_model.kpi_comparisons:
            story.append(PageBreak())
        else:
            story.append(Spacer(1, 12))
        heading = {
            "earnings_kpi": "MANAGEMENT COMMENTARY",
            "risk_factor_changes": "RISK FACTOR CHANGES",
            "material_events": "MATERIAL EVENTS",
            "regulatory_watch": "REGULATORY COVERAGE",
            "executive_brief": "KEY VERIFIED FINDINGS",
        }.get(task, "FINDINGS")
        story.append(Paragraph(heading, styles["pageTitle"]))
        for finding in findings[:8]:
            if finding.fact_or_inference == "fact":
                label = "Verified source fact" if finding.status == "verified" else "Fact"
                status_display = finding.status
            else:
                label = "Source-supported inference"
                status_display = "analyst interpretation"
            cat_display = _friendly_category(finding.category) if finding.category else ""
            block = [
                Paragraph(_esc(finding.title), styles["h2"]),
                Paragraph(
                    f"{label}  \u00b7  {status_display}  \u00b7  {finding.confidence} confidence"
                    + (f"  \u00b7  {_esc(cat_display)}" if cat_display else ""),
                    styles["small"],
                ),
                Paragraph(_esc(finding.body), styles["body"]),
            ]
            if finding.excerpt:
                block.append(Paragraph(f"\u201c{_esc(finding.excerpt)}\u201d", styles["quote"]))
            if finding.why_it_matters:
                block.append(
                    Paragraph(
                        f"<i>Why it matters (source-supported inference):</i> {_esc(finding.why_it_matters)}",
                        styles["small"],
                    )
                )
            story.append(_card(block, width))
            story.append(Spacer(1, 6))

    # Analyst actions — keep on the findings page to avoid one-card orphan pages
    if doc_model.analyst_actions:
        story.append(Spacer(1, 10))
        story.append(Paragraph("ANALYST ACTIONS", styles["pageTitle"]))
        rows = [Paragraph(f"{idx:02d}   {_esc(item)}", styles["body"]) for idx, item in enumerate(doc_model.analyst_actions[:8], start=1)]
        story.append(_card(rows, width))
        story.append(Spacer(1, 8))
        story.append(
            Paragraph(
                "Recommended audience: " + ", ".join(_friendly_audience(doc_model.recommended_audience_roles or meta.audience_roles or ["reviewer"])),
                styles["small"],
            )
        )

    # Sources — always include every filing used, including comparable
    story.append(PageBreak())
    story.append(Paragraph("SOURCE APPENDIX", styles["pageTitle"]))
    story.append(
        Paragraph(
            "Every filing actually used in this report, including the comparable period filing when a KPI or language comparison was made. Links open the primary document.",
            styles["small"],
        )
    )
    appendix_rows = [[
        Paragraph("<b>Role</b>", styles["table"]),
        Paragraph("<b>Form</b>", styles["table"]),
        Paragraph("<b>Filed</b>", styles["table"]),
        Paragraph("<b>Accession</b>", styles["table"]),
        Paragraph("<b>Link</b>", styles["table"]),
    ]]
    used = doc_model.sources or []
    if not used:
        for filing in run.get("liveFilings") or []:
            used.append(
                type("S", (), {
                    "role": "current",
                    "form": filing.get("form"),
                    "filing_date": filing.get("filingDate"),
                    "accession": filing.get("accession"),
                    "url": filing.get("url"),
                    "label": filing.get("form"),
                })()
            )
            if filing.get("priorAccession") or filing.get("priorUrl"):
                used.append(
                    type("S", (), {
                        "role": "comparable",
                        "form": filing.get("form"),
                        "filing_date": filing.get("priorFilingDate"),
                        "accession": filing.get("priorAccession"),
                        "url": filing.get("priorUrl"),
                        "label": "comparable",
                    })()
                )
    seen_acc: set[str] = set()
    for item in used:
        acc = getattr(item, "accession", None) or (item.get("accession") if isinstance(item, dict) else None)
        key = str(acc or getattr(item, "url", None) or "")
        if key in seen_acc:
            continue
        seen_acc.add(key)
        role = getattr(item, "role", None) or (item.get("role") if isinstance(item, dict) else "other")
        form = getattr(item, "form", None) or (item.get("form") if isinstance(item, dict) else "")
        filed = getattr(item, "filing_date", None) or (item.get("filing_date") if isinstance(item, dict) else "")
        url = getattr(item, "url", None) or (item.get("url") if isinstance(item, dict) else "")
        link = (
            f'<link href="{_esc(url)}" color="#111111"><u>Open filing</u></link>'
            if url and ("Archives/edgar" in url or "federalregister.gov" in url)
            else "—"
        )
        appendix_rows.append([
            Paragraph(_esc(_friendly_role(str(role or "other"))), styles["table"]),
            Paragraph(_esc(str(form or "")), styles["table"]),
            Paragraph(_esc(_friendly_date(str(filed) if filed else None)), styles["table"]),
            Paragraph(_esc(str(acc or "\u2014")), styles["table"]),
            Paragraph(link, styles["table"]),
        ])
    if len(appendix_rows) == 1:
        appendix_rows.append([
            Paragraph("—", styles["table"]),
            Paragraph("Sample", styles["table"]),
            Paragraph("—", styles["table"]),
            Paragraph("—", styles["table"]),
            Paragraph("—", styles["table"]),
        ])
    appendix = Table(appendix_rows, colWidths=[1.4 * inch, 1.1 * inch, 1.6 * inch, 3.3 * inch, 1.8 * inch])
    appendix.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), SOFT),
                ("GRID", (0, 0), (-1, -1), 0.35, RULE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("BACKGROUND", (0, 1), (-1, -1), CARD),
            ]
        )
    )
    story.append(appendix)
    story.append(Spacer(1, 16))
    story.append(
        Paragraph(
            "Nothing in this report is sent until an explicit human approval. "
            "Financial amounts are copied from tagged facts, not model arithmetic.",
            styles["center"],
        )
    )

    doc.build(story)
    return buffer.getvalue()


def pdf_page_count(pdf_bytes: bytes) -> int:
    try:
        from pypdf import PdfReader

        return len(PdfReader(BytesIO(pdf_bytes)).pages)
    except Exception:
        return max(1, pdf_bytes.count(b"/Type /Page"))


def pdf_contains_forbidden(pdf_bytes: bytes) -> list[str]:
    try:
        from pypdf import PdfReader

        text = "\n".join((page.extract_text() or "") for page in PdfReader(BytesIO(pdf_bytes)).pages)
    except Exception:
        text = pdf_bytes.decode("latin-1", errors="ignore")
    hits = []
    for pattern in FORBIDDEN_PATTERNS:
        if pattern.search(text):
            hits.append(pattern.pattern)
    lowered = text.lower()
    for needle in ("edgar_html", "section_fallback", "localhost", "127.0.0.1"):
        if needle in lowered:
            hits.append(needle)
    if re.search(r"\d{9,}\.0\b", text):
        hits.append("raw_float")
    return sorted(set(hits))
