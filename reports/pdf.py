"""PDF reports: the Event report (Overview page) and the Judge report (Details, Anomalies and Bias pages).

The charts and tables come from app/figures.py, the same code the dashboard pages use.
Charts are drawn with Plotly and converted to images with Kaleido. If a chart cannot be
converted, the report says so and carries on with the rest.
"""
from __future__ import annotations

import io
import re
import unicodedata
from datetime import datetime
from typing import Optional
from xml.sax.saxutils import escape

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from app import figures as F
from config import APP_VERSION, DEVIATION_BANDS

PAGE_W, PAGE_H = A4
MARGIN = 15 * mm
CONTENT_W = PAGE_W - 2 * MARGIN

ACCENT = colors.HexColor("#3b82d4")
MUTED = colors.HexColor("#57606a")
BORDER = colors.HexColor("#e5e7eb")
SURFACE = colors.HexColor("#f7f8fa")
LEVEL_COLORS = {  # callout background, left bar
    "success": (colors.HexColor("#e8f5e9"), colors.HexColor("#2e7d32")),
    "warning": (colors.HexColor("#fff8e1"), colors.HexColor("#f9a825")),
    "error": (colors.HexColor("#fdecea"), colors.HexColor("#c62828")),
    "info": (colors.HexColor("#e3f2fd"), colors.HexColor("#1565c0")),
}

_base = getSampleStyleSheet()
STYLES = {
    "title": ParagraphStyle("title", parent=_base["Title"], fontSize=20, leading=24, alignment=TA_LEFT, spaceAfter=2),
    "subtitle": ParagraphStyle("subtitle", parent=_base["Normal"], fontSize=10, textColor=MUTED, spaceAfter=10),
    "h1": ParagraphStyle("h1", parent=_base["Heading1"], fontSize=15, leading=18, textColor=ACCENT, spaceBefore=10, spaceAfter=6, keepWithNext=True),
    "h2": ParagraphStyle("h2", parent=_base["Heading2"], fontSize=11.5, leading=14, spaceBefore=10, spaceAfter=4, keepWithNext=True),
    "body": ParagraphStyle("body", parent=_base["Normal"], fontSize=9, leading=12.5, spaceAfter=4),
    "small": ParagraphStyle("small", parent=_base["Normal"], fontSize=8, leading=10.5, textColor=MUTED, spaceAfter=4, keepWithNext=True),
    "caption": ParagraphStyle("caption", parent=_base["Normal"], fontSize=8, leading=10.5, textColor=MUTED, spaceAfter=4),
    "cell": ParagraphStyle("cell", parent=_base["Normal"], fontSize=7, leading=8.5),
    "cellhead": ParagraphStyle("cellhead", parent=_base["Normal"], fontSize=7, leading=8.5, textColor=colors.white, fontName="Helvetica-Bold"),
    "kpi_label": ParagraphStyle("kpi_label", parent=_base["Normal"], fontSize=7.5, leading=9, textColor=MUTED),
    "kpi_value": ParagraphStyle("kpi_value", parent=_base["Normal"], fontSize=12, leading=14, fontName="Helvetica-Bold"),
}

FLAG_WORDS = {"✅": "Green", "🔴": "Red", "—": "—", "🟢⬆️": "Green Up", "🔴⬇️": "Red Down", "🟢↑": "Green Up", "🔴↓": "Red Down"}
FLAG_EXPLANATION = (
    "Flags only mark scores that deserve a closer look. They do not make decisions and do not mean a judge made a "
    "mistake. The reviewer makes the decision."
)


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------

def _clean(text) -> str:
    """Make text safe for the built-in PDF fonts: drop markdown marks, emoji and unsupported characters."""
    s = "" if text is None else str(text)
    s = s.replace("**", "").replace("−", "-").replace("≤", "<=").replace("±", "+/-").replace("σ", "sigma")
    out = []
    for ch in s:
        try:
            ch.encode("cp1252")
            out.append(ch)
        except UnicodeEncodeError:
            ascii_ch = unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode()
            out.append(ascii_ch)  # emoji and other symbols become empty
    return re.sub(r"[ \t]{2,}", " ", "".join(out)).strip()


def _p(text, style="body") -> Paragraph:
    return Paragraph(escape(_clean(text)).replace("\n", "<br/>"), STYLES[style])


def _fmt_cell(col: str, value) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "—"
    if isinstance(value, str) and value in FLAG_WORDS:
        return FLAG_WORDS[value]
    if isinstance(value, float):
        if "Deviation" in col:
            return f"{value:+.3f}"
        return f"{value:.3f}"
    return str(value)


# ---------------------------------------------------------------------------
# Building blocks
# ---------------------------------------------------------------------------

def _figure_image(fig, width: float = CONTENT_W) -> Optional[Image]:
    """Plotly figure as a PDF image, or None if charts cannot be rendered here."""
    try:
        px_w = 1000
        px_h = int(fig.layout.height or 400)
        png = fig.update_layout(template="plotly_white").to_image(format="png", width=px_w, height=px_h, scale=2)
    except Exception:  # Kaleido or Chrome not available
        return None
    return Image(io.BytesIO(png), width=width, height=width * px_h / px_w)


def _chart(fig, caption: str = "") -> list:
    """Flowables for one chart (image plus optional caption)."""
    if fig is None:
        return []
    img = _figure_image(fig)
    if img is None:
        return [_p("The chart could not be drawn in this report.", "small")]
    parts = [img]
    if caption:
        img.keepWithNext = True  # keep the caption on the same page as the chart
        parts.append(_p(caption, "caption"))
    # Flat flowables (no KeepTogether wrapper), so a heading above the chart stays with it
    return parts + [Spacer(1, 4)]


def _kpis(items: list[tuple[str, str]]) -> Table:
    n = len(items)
    data = [
        [Paragraph(escape(_clean(label)), STYLES["kpi_label"]) for label, _ in items],
        [Paragraph(escape(_clean(value)), STYLES["kpi_value"]) for _, value in items],
    ]
    t = Table(data, colWidths=[CONTENT_W / n] * n)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), SURFACE),
        ("BOX", (0, 0), (-1, -1), 0.5, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return t


def _callout(text: str, level: str = "info") -> Table:
    bg, bar = LEVEL_COLORS[level]
    t = Table([[Paragraph(escape(_clean(text)), STYLES["body"])]], colWidths=[CONTENT_W])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), bg),
        ("LINEBEFORE", (0, 0), (0, -1), 3, bar),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
    ]))
    return t


def _comments(text: str) -> list:
    """The reviewer's comments for a section (nothing if left empty)."""
    if not (text or "").strip():
        return []
    box = Table(
        [[Paragraph("Comments", STYLES["kpi_label"])], [_p(text.strip())]],
        colWidths=[CONTENT_W],
    )
    box.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.5, ACCENT),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f4f8fd")),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return [Spacer(1, 4), KeepTogether([box]), Spacer(1, 6)]


def _table(df: pd.DataFrame, weights: Optional[dict] = None) -> Table:
    """A DataFrame as a table that can run over several pages (the header row repeats)."""
    cols = list(df.columns)
    w = [(weights or {}).get(c, 1.0) for c in cols]
    total = sum(w)
    num_w = 8 * mm
    widths = [num_w] + [(CONTENT_W - num_w) * x / total for x in w]
    rows = [[Paragraph(escape(_clean(c)), STYLES["cellhead"]) for c in ["#"] + cols]]
    for idx, rec in df.iterrows():
        rows.append(
            [Paragraph(escape(str(idx)), STYLES["cell"])]
            + [Paragraph(escape(_clean(_fmt_cell(c, rec[c]))), STYLES["cell"]) for c in cols]
        )
    t = Table(rows, colWidths=widths, repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), ACCENT),
        ("GRID", (0, 0), (-1, -1), 0.25, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]
    for i in range(2, len(rows), 2):
        style.append(("BACKGROUND", (0, i), (-1, i), SURFACE))
    t.setStyle(TableStyle(style))
    return t


def _document(story: list, title: str, subtitle: str) -> bytes:
    buf = io.BytesIO()
    generated = datetime.now().strftime("%Y-%m-%d %H:%M")

    def _decorate(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(MUTED)
        canvas.drawString(MARGIN, 9 * mm, _clean(f"ScoreSpotter v{APP_VERSION}  |  {title}  |  generated {generated}"))
        canvas.drawRightString(PAGE_W - MARGIN, 9 * mm, f"Page {doc.page}")
        canvas.setStrokeColor(BORDER)
        canvas.line(MARGIN, 13 * mm, PAGE_W - MARGIN, 13 * mm)
        canvas.restoreState()

    doc = SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=MARGIN, bottomMargin=18 * mm,
        title=_clean(title), author="ScoreSpotter", subject=_clean(subtitle),
    )
    doc.build(story, onFirstPage=_decorate, onLaterPages=_decorate)
    return buf.getvalue()


def _limits_text(limits: dict) -> str:
    ranges = "; ".join(f"{label}: {limits[key]:.2f}" for key, label, _, _ in DEVIATION_BANDS)
    return (
        "Allowed deviation from the final score (in points) per score range: " + ranges + ". "
        "A score is flagged red when its deviation is larger than the allowed deviation."
    )


# ---------------------------------------------------------------------------
# Event report (Overview page)
# ---------------------------------------------------------------------------

def build_event_report(df_event: pd.DataFrame, event: str, competition_name: str, limits: dict) -> bytes:
    """PDF of the Overview page for one event (apparatus)."""
    story: list = [
        _p(f"Event Report: {event}", "title"),
        _p(f"{competition_name}  |  Generated {datetime.now():%Y-%m-%d}", "subtitle"),
        _callout(FLAG_EXPLANATION + " " + _limits_text(limits), "info"),
        Spacer(1, 6),
        _p("Key figures", "h1"),
        _kpis(F.overview_kpis(df_event)),
        _p("Scores per Score Range", "h1"),
        _p("How many scores fall in each score range that has its own allowed deviation.", "small"),
    ]
    story += _chart(F.fig_score_distribution(df_event))
    story += [
        _p("Flag Counts per Judge", "h1"),
        _p("How many of each judge's scores are green and red.", "small"),
    ]
    story += _chart(F.fig_flag_counts(df_event))

    story += [
        _p("Deviation Heatmap", "h1"),
        _p(
            "Each cell shows how far a judge's score was from the final score for that gymnast. "
            "Blue: scored below the final score (stricter). Red: scored above it (more generous). "
            "Darker colors mean a bigger difference. A well-calibrated judge shows mostly light colors; "
            "columns that are uniformly dark, or that flip sharply between colors, are worth reviewing.",
            "small",
        ),
    ]
    pivot = F.heatmap_pivot(df_event)
    story += _chart(F.fig_heatmap(pivot)) if not pivot.empty else [_p("No data for this event.", "small")]

    story.append(_p("Flagged Scores", "h1"))
    flagged = F.overview_flagged_table(df_event)
    if flagged.empty:
        story.append(_p("No red scores in this event."))
    else:
        story.append(_p(f"{len(flagged)} red scores, largest deviation first.", "small"))
        story.append(_table(flagged, {"Judge": 1.4, "Gymnast": 1.5, "Round": 1.3, "Anomaly Status": 1.1, "Apparatus": 1.1}))
    return _document(story, f"Event Report: {event}", competition_name)


# ---------------------------------------------------------------------------
# Judge report (Details, Anomalies and Bias pages)
# ---------------------------------------------------------------------------

def _strip_z(reason: str) -> str:
    """Remove the technical 'z = ..' part from an anomaly reason."""
    return re.sub(r";?\s*z = -?[\d.]+", "", reason).strip("; ")


def build_judge_report(
    df: pd.DataFrame,
    judge_id: str,
    event: str,
    competition_name: str,
    limits: dict,
    stats: dict,
    bias: dict,
    comments: Optional[dict] = None,
) -> bytes:
    """PDF with the Details, Anomalies and Bias pages for one judge.

    df: all scores of the competition (the other judges are needed for comparisons).
    comments: optional free text per section, keys "details", "anomalies" and "bias".
    """
    comments = comments or {}
    jdf = df[df["judge_id"] == judge_id].copy()
    judge_name = jdf["judge_name"].iloc[0]
    judge_country = jdf["judge_country"].iloc[0]
    story: list = [
        _p(f"Judge Report: {judge_name} ({judge_country})", "title"),
        _p(f"{event}  |  {competition_name}  |  Generated {datetime.now():%Y-%m-%d}", "subtitle"),
        _callout(FLAG_EXPLANATION + " " + _limits_text(limits), "info"),
    ]

    # ---- 1. Details ---------------------------------------------------------
    story.append(_p("1. Details", "h1"))
    if stats:
        mean_dev = stats.get("mean_signed_dev")
        pct_red = stats.get("pct_red")
        std = stats.get("std_dev")
        story.append(_kpis([
            ("Scores", str(stats.get("n_scores", "—"))),
            ("Mean Deviation (+ generous, - harsh)", f"{mean_dev:+.3f}" if mean_dev is not None else "—"),
            ("Red Rate", f"{pct_red * 100:.1f}%" if pct_red is not None else "—"),
            ("Consistency (lower is steadier)", f"{std:.3f}" if std is not None else "—"),
        ]))
        story.append(Spacer(1, 6))
        level, text = F.judge_assessment(stats)
        story.append(_callout(text, level))

    story.append(_p("Scores per Score Range", "h2"))
    story.append(_p("How many of this judge's scores fall in each score range that has its own allowed deviation.", "small"))
    story += _chart(F.fig_score_distribution(jdf))
    fig = F.fig_counting_scores(jdf)
    if fig is not None:
        story.append(_p("Counting scores", "h2"))
        story.append(_p("How often this judge's score was the highest or lowest of the panel (dropped) or counted.", "small"))
        story += _chart(fig)
    story.append(_p("Deviation in Running Order", "h2"))
    story += _chart(F.fig_deviation_order(jdf, limits))
    fig = F.fig_judge_vs_control(jdf)
    if fig is not None:
        story.append(_p("Judge Score vs E-control", "h2"))
        story += _chart(fig)
    story.append(_p("Flagged Scores", "h2"))
    flagged = F.judge_flagged_table(jdf)
    if flagged.empty:
        story.append(_p("No red flags for this judge."))
    else:
        story.append(_table(flagged, {"Gymnast": 1.6, "Round": 1.3, "Anomaly Status": 1.1}))
    story += _comments(comments.get("details", ""))

    # ---- 2. Anomalies -------------------------------------------------------
    story.append(_p("2. Anomalies", "h1"))
    story.append(_p(
        "Every score is compared with the final score to get its deviation. Anomalies are scores that do not fit the "
        "judge's own pattern: unusual size, unusual rank on the panel, or unusual compared with the E-control score. "
        "Review means worth a second look; Strong means very unusual.",
        "small",
    ))
    fig = F.fig_anomaly_control_chart(df, judge_id, judge_name)
    if fig is not None:
        story.append(_p("Deviation in Running Order", "h2"))
        story += _chart(
            fig,
            "Red: outside the limits. Orange: 7 or more scores in a row on the same side of typical. Blue: normal.",
        )
    else:
        story.append(_p("Not enough data to draw the chart for this judge.", "small"))
    story.append(_p("Anomaly Details", "h2"))
    rec = F.anomaly_records(df, judge_id)
    if rec.empty:
        story.append(_p("No anomalies detected for this judge."))
    else:
        table = pd.DataFrame({
            "Anomaly Status": rec["status_now"],
            "Reviewer Decision": rec["decision"],
            "Reviewer Note": rec["note"],
            "Gymnast": rec["gymnast_name"],
            "Round": rec["round"],
            "Judge's E Score": rec["e_score"],
            "Final E Score": rec["final_e"],
            "Deviation from Final Score": rec["deviation"],
            "Reason": rec["reason"].map(_strip_z),
        })
        table.index = range(1, len(table) + 1)
        story.append(_table(table, {"Reviewer Note": 1.2, "Reason": 2.0, "Gymnast": 1.3, "Reviewer Decision": 1.2, "Round": 1.5, "Deviation from Final Score": 1.3}))
    story += _comments(comments.get("anomalies", ""))

    # ---- 3. Bias ------------------------------------------------------------
    story.append(_p("3. Bias (own-country gymnasts)", "h1"))
    own_df = F.own_gymnasts_frame(jdf)
    if own_df.empty:
        story.append(_p(f"{judge_name} did not judge any gymnasts from {judge_country} in this competition."))
    else:
        mean_own, mean_other, gap = bias["mean_dev_own"], bias["mean_dev_other"], bias["home_bias_index"]
        story.append(_kpis([
            ("Own-country scores", str(bias["n_own"])),
            ("Avg deviation: own gymnasts", f"{mean_own:+.3f}" if mean_own is not None else "—"),
            ("Avg deviation: other gymnasts", f"{mean_other:+.3f}" if mean_other is not None else "—"),
            ("Home bias (own minus other)", f"{gap:+.3f}" if gap is not None else "—"),
        ]))
        story.append(Spacer(1, 6))
        level, text = F.bias_assessment(bias)
        story.append(_callout(text, level))

        story.append(_p("Own Gymnasts: Judge's Score vs Final Score", "h2"))
        story += _chart(
            F.fig_own_scores(df, own_df, judge_id, judge_name),
            "Each row is one performance by a gymnast from the judge's country. The big blue dot is this judge's score, "
            "the black diamond is the final score, and the small gray dots are the other judges' scores.",
        )
        rank = F.fig_own_rank(df, own_df)
        if rank is not None:
            fig_rank, n_top, n_ranked = rank
            story.append(_p("Own Gymnasts: Where the Judge's Score Ranked on the Panel", "h2"))
            story += _chart(fig_rank)
            story.append(_p(f"{judge_name} gave the highest score on the panel in {n_top} of {n_ranked} own-gymnast performances."))
        story.append(_p("Own-Country Scores Detail", "h2"))
        detail = F.own_country_table(own_df)
        detail.index = range(1, len(detail) + 1)
        story.append(_table(detail, {"Gymnast": 1.6, "Round": 1.3}))
    story += _comments(comments.get("bias", ""))

    return _document(story, f"Judge Report: {judge_name}", f"{event} | {competition_name}")
