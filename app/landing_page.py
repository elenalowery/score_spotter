"""
ScoreSpotter Home page: the start page, opened by main.py.
A hero banner, then a launch screen: choose a competition or import your own data.
Place gymnastics-arena-hero-2240x700.png in the assets/ folder at the repository root.
Shared styling (fonts, colours, buttons, wordmark) comes from theme.py.
"""
import base64
from pathlib import Path

import streamlit as st

from app.theme import wordmark_html

HERO_IMAGE = Path(__file__).parent.parent / "assets" / "gymnastics-arena-hero-2240x700.png"


@st.cache_data
def image_data_uri(path: str) -> str:
    """Return the image as a base64 data URI so CSS can use it as a background."""
    data = Path(path).read_bytes()
    return "data:image/png;base64," + base64.b64encode(data).decode()


# Falls back to a plain navy background if the image file isn't found.
if HERO_IMAGE.exists():
    bg = f"url('{image_data_uri(str(HERO_IMAGE))}')"
else:
    bg = "none"

CSS = """
<style>
header { visibility:hidden; }

.hero { position:relative; border-radius:10px; overflow:hidden;
  min-height:360px; padding:3rem 2.5rem; margin-bottom:2.5rem;
  background-color:var(--ink);
  background-image:
    linear-gradient(90deg, rgba(14,27,61,.88) 0%, rgba(14,27,61,.55) 55%, rgba(14,27,61,.15) 100%),
    HERO_BG;
  background-size:cover; background-position:center;
  display:flex; flex-direction:column; justify-content:center; color:#fff; }
.hero h1 { font-family:'Bricolage Grotesque',sans-serif; font-weight:800;
  font-size:clamp(2.2rem,5vw,3.6rem); line-height:1.04; letter-spacing:-0.025em;
  margin:0 0 1rem; max-width:34rem; color:#fff; }
.hero p { font-size:1.2rem; line-height:1.5; max-width:30rem; margin:0; color:#E6EBFA; }

/* White launch cards on the pale background; equal minimum height keeps the pair aligned */
.st-key-card_sample, .st-key-card_own { background:#fff; border:1px solid #DDE3F0;
  border-radius:10px; padding:1.25rem 1.5rem 1.5rem; min-height:15rem; }
.st-key-card_faq { background:#fff; border:1px solid #DDE3F0; border-radius:10px;
  padding:1.25rem 1.5rem 1.5rem; margin-top:1rem; }
.st-key-card_sample h3, .st-key-card_own h3, .st-key-card_faq h3 { padding-top:0; }

@media (max-width:700px) {
  .hero { padding:2rem 1.25rem; }
}
</style>
""".replace("HERO_BG", bg)

st.markdown(CSS, unsafe_allow_html=True)

st.markdown(
    wordmark_html()
    + """
<div class="hero">
<h1>Audit execution scores</h1>
<p>Upload competition results, review analysis and save reports.</p>
</div>
""",
    unsafe_allow_html=True,
)


def _go(page: str) -> None:
    st.session_state["nav_target"] = page


def _open_competition(gender: str) -> None:
    """Queue navigation to the Overview page with the given gender pre-selected."""
    st.session_state["selected_gender"] = gender
    st.session_state["nav_target"] = "📊 Overview"


# ---- Starting choices ----
col_sample, col_own = st.columns(2, gap="medium")

with col_sample:
    with st.container(key="card_sample"):
        st.subheader("Try a sample competition")
        st.markdown("Explore results from a preloaded meet.")
        st.button(
            "Men's sample data (generated)",
            key="home_men",
            width="stretch",
            on_click=_open_competition,
            args=("Men's",),
        )
        st.button(
            "Women's sample data (generated)",
            key="home_women",
            width="stretch",
            on_click=_open_competition,
            args=("Women's",),
        )

with col_own:
    with st.container(key="card_own"):
        st.subheader("Analyze your own data")
        st.markdown("Import a competition file to run the analysis.")
        st.button(
            "Import data",
            key="home_import",
            icon=":material/upload:",
            width="stretch",
            on_click=_go,
            args=("🗂️ Manage competition data",),
        )

# ---- FAQ ----
with st.container(key="card_faq"):
    st.subheader("Have questions?")
    st.markdown("Read the answers to common questions about how ScoreSpotter works.")
    st.button(
        "Read the FAQ",
        key="home_faq",
        icon=":material/help:",
        on_click=_go,
        args=("❓ FAQ",),
    )
