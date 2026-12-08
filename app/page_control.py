"""E-control page: switch E-control on or off for the whole analysis."""
import pandas as pd
import streamlit as st

import config
from db.control import (
    control_coverage, control_enabled, data_has_control, performances_without_control, set_control_enabled,
)
from db.database import data_summary, get_session, run_analysis

st.title("🎯 E-control")

if not config.CONTROL_ENABLED:
    st.toggle("Use E-control in the analysis", value=False, disabled=True)
    st.info(
        "E-control is switched off for now. E-control scores cannot be imported, and nothing in the analysis or "
        "the reports uses them."
    )
    st.stop()

st.markdown(
    "The **E-control** score is one extra reference score per routine, from a separate control panel, in addition to "
    "the scores of the 6 E-judges. When it is used, judges are also compared with it, not only with the final score."
)
st.markdown(
    "E-control is **all or nothing**. It is used for every routine or for none, so it can only be switched on when "
    "**every loaded routine has an E-control score**. Load the scores on **Manage competition data**."
)

db = get_session()
try:
    with_control, total = control_coverage(db)
    has_control = data_has_control(db)
    enabled = control_enabled(db)
    missing = [] if has_control else performances_without_control(db)
    has_scores = data_summary(db)["scores"] > 0
finally:
    db.close()

c1, c2 = st.columns(2)
c1.metric("Routines with an E-control score", f"{with_control} of {total}")
c2.metric("E-control in the analysis", "On" if (has_control and enabled) else "Off")

# The toggle is rebuilt whenever its value changes, so it always shows what is stored
use_control = st.toggle(
    "Use E-control in the analysis",
    value=has_control and enabled,
    disabled=not has_control,
    help="Applies to all pages and reports. Switching it re-runs the analysis.",
)

if has_control and use_control != enabled:
    with st.spinner("Updating the analysis…"):
        db = get_session()
        try:
            set_control_enabled(db, use_control)
            if has_scores:
                run_analysis(db)
        finally:
            db.close()
    st.cache_data.clear()
    st.rerun()

if has_control and enabled:
    st.caption(
        "On: E-control is part of the analysis on every page and in the reports: deviations from E-control, "
        "the anomaly check against E-control, the home-bias figures and the E-control charts."
    )
elif has_control:
    st.caption("Off: nothing in the analysis or the reports uses E-control.")
elif total == 0:
    st.info("No data is loaded. Import scores and E-control scores on **Manage competition data**.")
elif with_control == 0:
    st.info("No E-control scores are loaded, so E-control cannot be used. Import them on **Manage competition data**.")
else:
    st.warning(
        f"{total - with_control} of {total} routines have no E-control score, so E-control cannot be used. "
        "Import the missing scores on **Manage competition data**."
    )
    with st.expander("Routines without an E-control score"):
        st.dataframe(
            pd.DataFrame(missing).rename(columns={
                "performance_id": "Performance ID", "gymnast": "Gymnast", "apparatus": "Apparatus", "round": "Round",
            }),
            hide_index=True,
            use_container_width=True,
        )
