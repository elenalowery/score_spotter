"""Manage competition data page: clear data, import data, run analysis."""
from pathlib import Path

import streamlit as st
import pandas as pd

import config
import db as _db_pkg
from db.control import control_coverage
from db.database import get_session, clear_all_data, data_summary, run_analysis
from db.importer import (
    import_csv, validate_csv, ImportResult, ValidationReport, REQUIRED_COLUMNS,
    import_control_csv, validate_control_csv, ControlValidationReport,
)
from db.models import Import as ImportModel
from app.shared import friendly, number_rows

# Page layout (this page only): same top-of-page style as the Competition Overview
# (content 28px from the sidebar and the right edge, compact white metric cards)
st.markdown(
    """
<style>
.block-container { max-width:none; padding-left:28px; padding-right:28px; padding-top:calc(3.75rem - 11px); }
[data-testid="stHeader"] { background:var(--chalk); }
.st-key-im_header h1 { padding:0; }
.st-key-im_metrics [data-testid="stMetricValue"] { font-size:1.6rem; }
.st-key-im_metrics [data-testid="stMetric"] { min-height:7.5rem; background:#fff; }
</style>
""",
    unsafe_allow_html=True,
)

with st.container(key="im_header"):
    st.title("🗂️ Manage competition data")

user = st.session_state.get("user", {})
if user.get("role") not in ("admin",):
    st.error("Only admins can manage competition data.")
    st.stop()

TEMPLATE_DIR = Path(_db_pkg.__file__).resolve().parent.parent / "data" / "templates"
SAMPLE_FILES = {
    6: [
        ("Men's sample (5 records)", "sample_mens_5_records.csv"),
        ("Women's sample (5 records)", "sample_womens_5_records.csv"),
    ],
    4: [
        ("Men's sample (5 records)", "sample_mens_5_records_4_escores.csv"),
        ("Women's sample (5 records)", "sample_womens_5_records_4_escores.csv"),
    ],
}
CONTROL_SAMPLE_FILES = [
    ("Men's E-control sample", "sample_mens_5_control_scores.csv"),
    ("Women's E-control sample", "sample_womens_5_control_scores.csv"),
]

COLUMN_GUIDE = pd.DataFrame(
    [
        ("competition_id", "Yes", "Short code for the competition. Use MWCH2025 (men) or WWCH2025 (women) so the data appears as the Men's or Women's sample data on the Home page.", "MWCH2025"),
        ("competition_name", "No", "Display name of the competition.", "Men's World Championships 2025"),
        ("competition_date", "Yes", "Date in YYYY-MM-DD format.", "2025-10-14"),
        ("round", "Yes", "Round of the competition.", "Qualification"),
        ("apparatus", "Yes", "Event (apparatus).", "Floor"),
        ("performance_id", "Yes", "Unique ID of one routine. Repeated on every row (all judges) of that routine.", "MWCH2025-Q-FX-0001"),
        ("gymnast_id", "Yes", "Unique ID of the gymnast.", "G001"),
        ("gymnast_name", "Yes", "Name of the gymnast.", "K. Hashimoto"),
        ("gymnast_country", "Yes", "3-letter country code (ISO).", "JPN"),
        ("judge_id", "Yes", "Unique ID of the judge.", "MJ_FX_E1"),
        ("judge_name", "Yes", "Name of the judge.", "A. Tanaka"),
        ("judge_country", "Yes", "3-letter country code (ISO).", "JPN"),
        ("panel_position", "Yes", "Position on the panel: E1 to E4 (4 E-scores) or E1 to E6 (6 E-scores).", "E1"),
        ("score_role", "Yes", "Always E.", "E"),
        ("e_score", "Yes", "The judge's E score, a number from 0 to 10.", "9.172"),
        ("final_e_score", "Yes", "The final E score of the routine, 0 to 10. Same on every row of a routine.", "8.881"),
        ("notes", "No", "Free text.", "Own-country judge"),
    ],
    columns=["Column", "Required", "What to enter", "Example"],
)

CONTROL_GUIDE = pd.DataFrame(
    [
        ("performance_id", "Yes", "The routine this E-control score belongs to. Must match a `performance_id` that is already loaded.", "MWCH2025-Q-FX-0001"),
        ("control_score", "Yes", "The E-control score of the routine, a number from 0 to 10.", "8.836"),
    ],
    columns=["Column", "Required", "What to enter", "Example"],
)

# Filled at the end of the script so it reflects changes made further down the page
status_box = st.container()


def _read_summary() -> dict:
    db = get_session()
    try:
        return data_summary(db)
    finally:
        db.close()


# ---------------------------------------------------------------------------
# 1. Clear current data
# ---------------------------------------------------------------------------
st.divider()
st.header("1. Clear current data")
summary = _read_summary()
st.markdown(
    "Permanently removes **all loaded competition data**: scores, analysis results, reviewer overwrites "
    "and import history. Use this before loading a new set of data. This cannot be undone."
)


def _do_clear() -> None:
    db = get_session()
    try:
        removed = clear_all_data(db, user)
    finally:
        db.close()
    st.cache_data.clear()
    st.session_state["confirm_clear"] = False
    st.session_state["manage_msg"] = f"All data cleared ({removed['scores']} scores removed)."


confirm = st.checkbox("I understand that all loaded data will be deleted.", key="confirm_clear")
st.button(
    "🗑️ Clear all data",
    on_click=_do_clear,
    disabled=not (confirm and summary["scores"] > 0),
    help="Tick the box above to enable. Disabled when no data is loaded." if summary["scores"] else "No data is loaded.",
)
if "manage_msg" in st.session_state:
    st.success(st.session_state.pop("manage_msg"))

# ---------------------------------------------------------------------------
# 2. Import data
# ---------------------------------------------------------------------------
st.divider()
st.header("2. Import data")

st.info(
    "**Your file must be structured exactly like the sample files for men's and women's gymnastics.** "
    "Use a CSV file with a header row, the same column names (spelled exactly as below, lowercase, with underscores), "
    "and one row for each judge's score."
)

st.subheader("Number of E-scores per performance")
panel_size = st.radio(
    "How many E-scores does each performance in your dataset have?",
    options=[6, 4],
    format_func=lambda n: f"{n} E-scores",
    horizontal=True,
    key="import_panel_size",
)

st.subheader("Sample files")
st.caption("Download a sample, check the structure, and use it as a template for your own data. "
           f"Each sample has 5 performances with {panel_size} E-judge rows each.")
sample_files = SAMPLE_FILES[panel_size]
sample_cols = st.columns(len(sample_files))
for col, (label, filename) in zip(sample_cols, sample_files):
    path = TEMPLATE_DIR / filename
    if path.exists():
        col.download_button(f"⬇️ {label}", path.read_bytes(), filename, "text/csv", key=f"dl_{filename}", use_container_width=True)
    else:
        col.warning(f"{filename} not found")

with st.expander("Required format: columns and rules", expanded=True):
    st.dataframe(COLUMN_GUIDE, hide_index=True, use_container_width=True)
    st.markdown(
        "**Rules**\n"
        f"- Each performance (same `performance_id`) must have **exactly {panel_size} rows with `score_role` = E** (panel positions E1 to E{panel_size}).\n"
        + (
            "- **E-control scores are optional and come in their own file** (see \"E-control scores\" below the upload). "
            "Older files that still have a row with `score_role` = `E-CONTROL` are accepted; that row is stored as the E-control score.\n"
            if config.CONTROL_ENABLED else
            "- E-control scores are switched off for now. Rows with `score_role` = `E-CONTROL` are left out of the import.\n"
        )
        + "- `final_e_score` must be the same on every row of a performance.\n"
        "- Scores must be numbers between 0 and 10, and dates must be written as YYYY-MM-DD.\n"
        "- A gymnast must have the same country throughout a competition.\n"
        "- Use the competition codes `MWCH2025` and `WWCH2025` for the data to appear as the Men's and Women's sample data on the Home page."
    )

st.subheader("Upload your file")
uploaded = st.file_uploader("Select CSV file", type=["csv"])

opt1, opt2 = st.columns(2)
require_full_panel = opt1.checkbox(f"Require exactly {panel_size} E-judges per performance", value=True)
abort_on_reject = opt2.checkbox("Abort if any rows are rejected", value=False)


def _rows_table(rejected) -> pd.DataFrame:
    df = pd.DataFrame([
        {
            "Row in File": r.row_index + 2,  # +2: header line, and rows are counted from 1
            "Reason": r.reason,
            **{k: v for k, v in r.row_data.items() if k in ("performance_id", "judge_id", "e_score", "panel_position")},
        }
        for r in rejected
    ])
    return friendly(df)


def show_validation(rep: ValidationReport) -> None:
    """Show the result of validating a file against the required format."""
    if rep.error:
        st.error(f"❌ {rep.error}")
        return

    if rep.already_imported:
        st.warning("⚠️ This exact file has already been imported. Importing it again will make no changes.")

    if rep.missing_columns:
        st.error(
            f"❌ **{len(rep.missing_columns)} required column(s) missing:** "
            + ", ".join(f"`{c}`" for c in rep.missing_columns)
        )
        for col, guess in rep.suggestions.items():
            st.write(f"- `{col}` was not found. Your file has `{guess}`; rename it to `{col}`?")
    else:
        st.success("✅ All required columns are present.")

    if rep.unknown_columns:
        st.warning(
            "These columns are not part of the format and will be ignored: "
            + ", ".join(f"`{c}`" for c in rep.unknown_columns)
        )

    with st.expander("Column check", expanded=bool(rep.missing_columns)):
        check = pd.DataFrame({
            "Required column": REQUIRED_COLUMNS,
            "In your file": ["✅ Found" if c in rep.columns_found else "❌ Missing" for c in REQUIRED_COLUMNS],
        })
        st.dataframe(check, hide_index=True, use_container_width=True)

    if rep.missing_columns:
        st.info("Fix the missing columns, then validate again. Rows can only be checked once all columns are present.")
        return

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Rows in file", rep.total_rows)
    m2.metric("Rows ready to import", rep.valid_rows)
    m3.metric("Rows with problems", len(rep.rejected))
    m4.metric("Performances", rep.n_performances)

    if rep.warnings:
        with st.expander(f"⚠️ {len(rep.warnings)} warning(s)"):
            for w in rep.warnings:
                st.write(f"- {w}")
    if rep.rejected:
        st.warning(f"⚠️ {len(rep.rejected)} row(s) have problems and would be left out of the import.")
        with st.expander("Rows with problems", expanded=True):
            st.dataframe(number_rows(_rows_table(rep.rejected)), use_container_width=True)
    if rep.ready_to_import and not rep.rejected:
        st.success("✅ The file format is valid and ready to import.")
    elif not rep.ready_to_import:
        st.error("❌ No rows can be imported from this file.")


btn_validate, btn_import, _ = st.columns([1, 1, 3])
validate_clicked = btn_validate.button("✅ Validate format", disabled=uploaded is None, use_container_width=True)
import_clicked = btn_import.button("📥 Import", type="primary", disabled=uploaded is None, use_container_width=True)
if uploaded is None:
    st.caption("Upload a CSV file to enable validation and import.")

if uploaded is not None and (validate_clicked or import_clicked):
    file_bytes = uploaded.getvalue()
    db = get_session()
    try:
        report = validate_csv(file_bytes, require_full_panel=require_full_panel, db=db, panel_size=panel_size)
    finally:
        db.close()

    if validate_clicked:
        st.subheader("Validation result")
        show_validation(report)
    else:
        if not report.columns_ok or report.valid_rows == 0:
            st.subheader("Import not done")
            show_validation(report)
        else:
            with st.spinner("Importing…"):
                db = get_session()
                try:
                    result: ImportResult = import_csv(
                        file_bytes,
                        filename=uploaded.name,
                        db=db,
                        user_id=user.get("id"),
                        require_full_panel=require_full_panel,
                        panel_size=panel_size,
                        abort_on_reject=abort_on_reject,
                    )
                finally:
                    db.close()

            if result.already_imported:
                st.warning(f"⚠️ This file was already imported (import ID {result.import_id}). No changes made.")
            elif abort_on_reject and result.rejected:
                st.error(f"❌ Import cancelled: {len(result.rejected)} row(s) have problems and 'Abort if any rows are rejected' is ticked.")
                with st.expander("Rows with problems", expanded=True):
                    st.dataframe(number_rows(_rows_table(result.rejected)), use_container_width=True)
            else:
                st.cache_data.clear()
                st.success(
                    f"✅ Import complete: {result.rows_ok} rows imported, {result.rows_rejected} rejected. "
                    "Now run the analysis (section 3) to see the data in the dashboards."
                )
                if result.warnings:
                    with st.expander(f"⚠️ {len(result.warnings)} warnings"):
                        for w in result.warnings:
                            st.write(f"- {w}")
                if result.rejected:
                    with st.expander(f"❌ {len(result.rejected)} rejected rows"):
                        rej_df = number_rows(_rows_table(result.rejected))
                        st.dataframe(rej_df, use_container_width=True)
                        st.download_button("⬇️ Download rejected rows CSV", rej_df.to_csv(index=False), "rejected_rows.csv", "text/csv")

if config.CONTROL_ENABLED:
    # ---------------------------------------------------------------------------
    # E-control scores (own file, one row per performance)
    # ---------------------------------------------------------------------------
    st.subheader("E-control scores (optional)")
    st.markdown(
        "E-control scores have **their own file**, with one row per routine, linked to the scores above by `performance_id`. "
        "**Import the scores first**, then this file. E-control is all or nothing: it can only be used when "
        "**every loaded routine has an E-control score**. You can load the file in several parts; E-control is "
        "switched on from the **E-control** page once all routines are covered."
    )
    with st.expander("Required format: columns and rules"):
        st.dataframe(CONTROL_GUIDE, hide_index=True, use_container_width=True)
        st.markdown(
            "- One row per routine. A `performance_id` that appears more than once is rejected.\n"
            "- The `performance_id` must already be loaded. Unknown ones are rejected.\n"
            "- A routine that already has an E-control score gets the new value."
        )
    ctrl_sample_cols = st.columns(len(CONTROL_SAMPLE_FILES))
    for col, (label, filename) in zip(ctrl_sample_cols, CONTROL_SAMPLE_FILES):
        path = TEMPLATE_DIR / filename
        if path.exists():
            col.download_button(f"⬇️ {label}", path.read_bytes(), filename, "text/csv", key=f"dl_{filename}", use_container_width=True)
        else:
            col.warning(f"{filename} not found")

    ctrl_uploaded = st.file_uploader("Select E-control CSV file", type=["csv"], key="control_upload")


    def _control_rows_table(rejected) -> pd.DataFrame:
        return pd.DataFrame([
            {
                "Row in File": r.row_index + 2,
                "Reason": r.reason,
                "Performance ID": r.row_data.get("performance_id"),
                "E-control Score": r.row_data.get("control_score"),
            }
            for r in rejected
        ])


    def show_control_validation(rep: ControlValidationReport) -> None:
        if rep.error:
            st.error(f"❌ {rep.error}")
            return
        if rep.already_imported:
            st.warning("⚠️ This exact file has already been imported. Importing it again will make no changes.")
        if rep.missing_columns:
            st.error("❌ Required column(s) missing: " + ", ".join(f"`{c}`" for c in rep.missing_columns))
            return
        if rep.unknown_columns:
            st.warning("These columns are not part of the format and will be ignored: " + ", ".join(f"`{c}`" for c in rep.unknown_columns))
        m1, m2, m3 = st.columns(3)
        m1.metric("Rows in file", rep.total_rows)
        m2.metric("Rows ready to import", rep.valid_rows)
        m3.metric("Rows with problems", len(rep.rejected))
        if rep.rejected:
            st.warning(f"⚠️ {len(rep.rejected)} row(s) have problems and would be left out of the import.")
            with st.expander("Rows with problems", expanded=True):
                st.dataframe(number_rows(_control_rows_table(rep.rejected)), use_container_width=True)
        if rep.ready_to_import and not rep.rejected:
            st.success("✅ The file format is valid and ready to import.")
        elif not rep.ready_to_import:
            st.error("❌ No rows can be imported from this file.")


    ctrl_validate_clicked, ctrl_import_clicked, _ = st.columns([1, 1, 3])
    ctrl_validate = ctrl_validate_clicked.button(
        "✅ Validate E-control file", disabled=ctrl_uploaded is None, use_container_width=True, key="control_validate",
    )
    ctrl_import = ctrl_import_clicked.button(
        "📥 Import E-control", type="primary", disabled=ctrl_uploaded is None, use_container_width=True, key="control_import",
    )
    if ctrl_uploaded is None:
        st.caption("Upload an E-control CSV file to enable validation and import.")

    if ctrl_uploaded is not None and (ctrl_validate or ctrl_import):
        ctrl_bytes = ctrl_uploaded.getvalue()
        db = get_session()
        try:
            ctrl_report = validate_control_csv(ctrl_bytes, db=db)
        finally:
            db.close()

        if ctrl_validate:
            st.subheader("Validation result")
            show_control_validation(ctrl_report)
        elif not ctrl_report.ready_to_import and not ctrl_report.already_imported:
            st.subheader("Import not done")
            show_control_validation(ctrl_report)
        else:
            db = get_session()
            try:
                ctrl_result = import_control_csv(ctrl_bytes, ctrl_uploaded.name, db, user_id=user.get("id"))
                with_control, total = control_coverage(db)
            finally:
                db.close()
            if ctrl_result.already_imported:
                st.warning(f"⚠️ This file was already imported (import ID {ctrl_result.import_id}). No changes made.")
            else:
                st.cache_data.clear()
                st.success(
                    f"✅ Import complete: {ctrl_result.rows_ok} E-control scores imported, {ctrl_result.rows_rejected} rejected. "
                    "Now run the analysis (section 3) so that it uses them."
                )
                if ctrl_result.rejected:
                    with st.expander(f"❌ {len(ctrl_result.rejected)} rejected rows"):
                        st.dataframe(number_rows(_control_rows_table(ctrl_result.rejected)), use_container_width=True)
            if with_control == total:
                st.success(f"All {total} routines have an E-control score. You can switch E-control on, on the **E-control** page.")
            else:
                st.warning(
                    f"{with_control} of {total} routines have an E-control score. "
                    "E-control can only be used when all of them do."
                )


# ---------------------------------------------------------------------------
# 3. Run analysis
# ---------------------------------------------------------------------------
st.divider()
st.header("3. Run analysis")
st.markdown(
    "The analysis is done **on the data currently loaded**. It compares every judge's score with the final score, "
    "assigns the green/red flags and looks for anomalies. "
    "Run it after importing data, and again whenever you import more. "
    "Reviewer overwrites of anomalies are kept."
)

summary = _read_summary()
has_data = summary["scores"] > 0
if st.button(
    "▶️ Run analysis",
    type="primary",
    disabled=not has_data,
    help=None if has_data else "Load data first (section 2).",
):
    with st.spinner("Analyzing loaded data…"):
        db = get_session()
        try:
            outcome = run_analysis(db)
        finally:
            db.close()
    st.cache_data.clear()
    st.success(
        f"✅ Analysis complete: {outcome['scores_analyzed']} scores analyzed, "
        f"{outcome['anomalies']} anomalies found."
    )
    summary = _read_summary()

if not has_data:
    st.caption("No data is loaded, so the analysis cannot be run. Import data first (section 2).")
elif summary["analyzed"] == 0:
    st.warning("⚠️ Data is loaded but has not been analyzed yet. Click **Run analysis**.")
elif summary["analyzed"] < summary["scores"]:
    st.warning("⚠️ New data has been loaded since the last analysis. Click **Run analysis** to include it.")
else:
    st.caption(f"Analysis is up to date ({summary['analyzed']} scores analyzed).")

# ---------------------------------------------------------------------------
# Import history
# ---------------------------------------------------------------------------
st.divider()
st.subheader("Import History")

db = get_session()
try:
    imports = db.query(ImportModel).order_by(ImportModel.imported_at.desc()).all()
finally:
    db.close()

if imports:
    hist = pd.DataFrame([{
        "Import ID": i.import_id,
        "Filename": i.filename,
        "Imported At": i.imported_at,
        "Rows OK": i.rows_ok,
        "Rows Rejected": i.rows_rejected,
        "SHA256": i.sha256[:12] + "…",
    } for i in imports])
    st.dataframe(number_rows(hist), use_container_width=True)
else:
    st.info("No imports yet.")

# ---------------------------------------------------------------------------
# Status (rendered at the top of the page)
# ---------------------------------------------------------------------------
summary = _read_summary()
with status_box:
    st.subheader("Currently loaded")
    if summary["scores"] == 0:
        st.info("No data is loaded.")
    else:
        with st.container(key="im_metrics"):
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Competitions", summary["competitions"], border=True)
            c2.metric("Performances", summary["performances"], border=True)
            c3.metric("Judge scores", summary["scores"], border=True)
            c4.metric("Analyzed", "Yes" if summary["analyzed"] >= summary["scores"] else "Not yet", border=True)
