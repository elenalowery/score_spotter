"""ScoreSpotter look and feel, shared by every page (matches the landing page)."""
import base64
import io
from functools import lru_cache
from pathlib import Path

import streamlit as st

MASCOT_IMAGE = Path(__file__).parent.parent / "assets" / "scorespotter-mascot.png"
MASCOT_SIZE_PX = 96  # source is 1254px; shrunk (2x the 48px display size) so it is cheap to embed on every run

THEME_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,700;12..96,800&family=DM+Sans:wght@400;500;700&display=swap');
:root { --ink:#0E1B3D; --mat:#1F3FBF; --chalk:#F4F6FA; }
html, body, [class*="css"], .stApp { font-family:'DM Sans',sans-serif; color:var(--ink); }
.stApp { background:var(--chalk); }
[data-testid="stHeader"] { background:var(--chalk); }
#MainMenu, footer { visibility:hidden; }
.block-container { max-width:1120px; padding-top:1.5rem; padding-bottom:3rem; }

h1, h2, h3 { font-family:'Bricolage Grotesque',sans-serif; font-weight:800;
  letter-spacing:-0.02em; color:var(--ink); }

[data-testid="stSidebar"] { background:#fff; }

.wordmark { font-family:'Bricolage Grotesque',sans-serif; font-weight:800;
  font-size:1.4rem; letter-spacing:-0.01em; padding:.25rem 0 1.25rem;
  display:flex; align-items:center; gap:.5rem; }
.wordmark span { color:var(--mat); }
.wordmark img { height:3rem; width:3rem; object-fit:contain; }

.stButton > button:not([data-testid="stBaseButton-tertiary"]), .stDownloadButton > button {
  background:var(--mat); color:#fff; border:2px solid var(--mat); border-radius:6px;
  font-weight:700; transition:background .15s ease; }
.stButton > button:not([data-testid="stBaseButton-tertiary"]):hover, .stDownloadButton > button:hover {
  background:#17318f; color:#fff; border-color:#17318f; }
.stButton > button:focus-visible, .stDownloadButton > button:focus-visible {
  outline:3px solid var(--mat); outline-offset:3px; }

/* Text-link buttons */
.stButton > button[data-testid="stBaseButton-tertiary"] { color:var(--mat); font-weight:500;
  text-decoration:underline; padding-left:0; }
.stButton > button[data-testid="stBaseButton-tertiary"]:hover { color:#17318f; background:transparent; }
</style>
"""


def apply_theme(content_top: str | None = None) -> None:
    """Inject the shared CSS. Call once per run, before the page is drawn.

    content_top: optional padding-top for the page content (e.g. "3.75rem"). It is part of this one
    markdown call because a separate st.markdown would add its own element, and so a gap, above the page.
    """
    extra = f"<style>.block-container {{ padding-top:{content_top}; }}</style>" if content_top else ""
    st.markdown(THEME_CSS + extra, unsafe_allow_html=True)


@lru_cache(maxsize=1)
def _mascot_data_uri() -> str:
    """Small base64 PNG of the mascot, or "" if the file is missing."""
    if not MASCOT_IMAGE.exists():
        return ""
    from PIL import Image

    with Image.open(MASCOT_IMAGE) as im:
        im.thumbnail((MASCOT_SIZE_PX, MASCOT_SIZE_PX))
        buf = io.BytesIO()
        im.save(buf, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def wordmark_html() -> str:
    uri = _mascot_data_uri()
    mascot = f'<img src="{uri}" alt="ScoreSpotter mascot">' if uri else ""
    return f'<div class="wordmark">{mascot}<div>Score<span>Spotter</span></div></div>'
