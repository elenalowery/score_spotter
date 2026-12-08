"""Each Streamlit session gets its own private in-memory database."""
import db.database as database
from streamlit.testing.v1 import AppTest


def _script() -> None:
    import streamlit as st
    from db.database import get_session, set_setting, get_setting

    db = get_session()
    try:
        if st.session_state.get("seed"):
            set_setting(db, "owner", st.session_state["seed"])
        st.session_state["seen"] = get_setting(db, "owner")
    finally:
        db.close()


def _run(seed: str | None) -> AppTest:
    at = AppTest.from_function(_script)
    if seed:
        at.session_state["seed"] = seed
    return at.run()


def test_outside_streamlit_uses_configured_engine():
    assert database.current_engine() is database.engine


def test_sessions_do_not_share_data():
    first = _run("alice")
    second = _run(None)
    assert first.session_state["seen"] == "alice"
    assert second.session_state["seen"] is None


def test_data_survives_reruns_within_a_session():
    at = _run("alice")
    at.session_state["seed"] = None
    at.run()
    assert at.session_state["seen"] == "alice"



def _limits_script() -> None:
    import streamlit as st
    from core.metrics import get_deviation_limits, limit_setting_key
    from db.database import get_session, set_setting

    db = get_session()
    try:
        if st.session_state.get("new_limit") is not None:
            for key in get_deviation_limits(db):
                set_setting(db, limit_setting_key(key), str(st.session_state["new_limit"]))
        st.session_state["limits"] = get_deviation_limits(db)
    finally:
        db.close()


def test_deviation_limits_are_per_session():
    from config import DEVIATION_BANDS
    defaults = {key: default for key, _, _, default in DEVIATION_BANDS}

    changed = AppTest.from_function(_limits_script)
    changed.session_state["new_limit"] = 0.77
    changed.run()
    other = AppTest.from_function(_limits_script).run()

    assert set(changed.session_state["limits"].values()) == {0.77}
    assert other.session_state["limits"] == defaults
    # the shared configuration defaults were not modified either
    assert {key: default for key, _, _, default in DEVIATION_BANDS} == defaults
