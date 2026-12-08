"""Reports page — download Event and Judge reports as PDF."""
import streamlit as st

from app.shared import cached_scores_df, _GENDER_COMP
from core.metrics import judge_stats, get_deviation_limits
from core.bias import home_bias_for_judge
from db.database import get_session
from db.models import Competition
from reports.pdf import build_event_report, build_judge_report

st.title("📄 Reports")

df_full = cached_scores_df()
if df_full.empty or df_full["deviation"].isna().all():
    st.info("No analyzed data yet. Go to **Manage competition data** to import data and run the analysis.")
    st.stop()

# Reports cover the competition chosen on the Home page
comp_filter = _GENDER_COMP.get(st.session_state.get("selected_gender"))
if comp_filter:
    df_full = df_full[df_full["competition_id"] == comp_filter]
if df_full.empty:
    st.info("No data for the selected competition.")
    st.stop()

db = get_session()
try:
    limits = get_deviation_limits(db)
    comp = db.get(Competition, df_full["competition_id"].iloc[0])
    comp_name = comp.name if comp else str(df_full["competition_id"].iloc[0])
finally:
    db.close()

st.caption(f"Competition: **{comp_name}**")

report_type = st.radio(
    "Report type",
    ["Event report", "Judge report"],
    horizontal=True,
    help="**Event report:** the Overview page for one event. "
         "**Judge report:** the Details, Anomalies and Bias pages for one judge, with your comments.",
)


def _offer_download(key: str, label: str, file_name: str) -> None:
    """Show the download button for a PDF kept in session_state under `key`."""
    pdf = st.session_state.get(key)
    if pdf and pdf["file_name"] == file_name:
        st.success("Your report is ready.")
        st.download_button(label, pdf["bytes"], file_name, "application/pdf")


if report_type == "Event report":
    st.write("A PDF copy of the **Overview** page for one event.")
    events = sorted(df_full["apparatus"].dropna().unique().tolist())
    event = st.selectbox("Select event", events, filter_mode=None)
    file_name = f"event_report_{event.replace(' ', '_')}.pdf"

    if st.button("🖨️ Create event report"):
        with st.spinner("Creating the report…"):
            try:
                pdf_bytes = build_event_report(
                    df_full[df_full["apparatus"] == event], event, comp_name, limits,
                )
                st.session_state["report_pdf"] = {"file_name": file_name, "bytes": pdf_bytes}
            except Exception as e:
                st.session_state.pop("report_pdf", None)
                st.error(f"The report could not be created: {e}")
    _offer_download("report_pdf", "⬇️ Download event report (PDF)", file_name)

else:
    st.write(
        "A PDF with the **Details**, **Anomalies** and **Bias** pages for one judge. "
        "Add your own comments below; they are printed under each section."
    )
    judges = (
        df_full[["judge_id", "judge_name", "apparatus"]]
        .drop_duplicates(subset=["judge_id"])
        .sort_values(["apparatus", "judge_name"])
    )
    judge_labels = {r.judge_id: f"{r.apparatus} - {r.judge_name}" for r in judges.itertuples()}
    judge_id = st.selectbox(
        "Select Judge",
        judges["judge_id"].tolist(),
        format_func=judge_labels.get,
        filter_mode=None,  # select from the list only; typing is disabled
    )

    c_details = st.text_area("Comments on Details (optional)", height=80)
    c_anomalies = st.text_area("Comments on Anomalies (optional)", height=80)
    c_bias = st.text_area("Comments on Bias (optional)", height=80)
    file_name = f"judge_report_{judge_id}.pdf"

    if st.button("🖨️ Create judge report"):
        with st.spinner("Creating the report…"):
            try:
                db = get_session()
                try:
                    stats = judge_stats(judge_id, db, competition_id=comp_filter)
                finally:
                    db.close()
                bias = home_bias_for_judge(judge_id, df_full, competition_id=comp_filter)
                event = judges.loc[judges["judge_id"] == judge_id, "apparatus"].iloc[0]
                pdf_bytes = build_judge_report(
                    df_full, judge_id, event, comp_name, limits, stats, bias,
                    {"details": c_details, "anomalies": c_anomalies, "bias": c_bias},
                )
                st.session_state["report_pdf"] = {"file_name": file_name, "bytes": pdf_bytes}
            except Exception as e:
                st.session_state.pop("report_pdf", None)
                st.error(f"The report could not be created: {e}")
    _offer_download("report_pdf", "⬇️ Download judge report (PDF)", file_name)
