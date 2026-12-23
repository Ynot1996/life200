"""Shared helpers for the Streamlit pages."""

from typing import NoReturn

import pandas as pd
import streamlit as st
from sqlalchemy.orm import Session

from life200.core.config import get_settings
from life200.db.session import get_engine, get_sessionmaker
from life200.services import tailor
from life200.services.jobs_view import load_jobs
from life200.services.roles import job_level, role_group

SPONSOR_LABELS = {
    "licensed": "Licensed sponsor",
    "likely": "Likely sponsor",
    "agency": "Recruitment agency",
    "training": "Paid course",
    "not_found": "Not on register",
    "unknown": "Unknown",
    "not_uk": "Outside UK",
}
MARKETS = {"gb": "🇬🇧 UK", "sg": "🇸🇬 Singapore", "jp": "🇯🇵 Japan", "tw": "🇹🇼 Taiwan"}
# Choices for the UK sponsor filter. "Outside UK" is a tag, not a choice: the filter only
# applies to UK jobs.
SPONSOR_FILTER = [s for s in SPONSOR_LABELS if s != "not_uk"]
# Where a job's link takes you, by source.
APPLY_ON = {
    "employer": "Company site",
    "adzuna": "Adzuna",
    "japandev": "Japan Dev",
    "jooble": "Jooble",
}
SOURCE_CREDIT = (
    "Jobs by [Adzuna](https://www.adzuna.co.uk), [Japan Dev](https://japan-dev.com) "
    "and [Jooble](https://jooble.org)"
)


@st.cache_data(ttl=300)
def junior_jobs() -> pd.DataFrame:
    """Only junior and intern roles: everything unclear or senior is left out."""
    df = load_jobs(get_engine())
    df = df[df["Level"] == "junior"].reset_index(drop=True)
    return df.assign(
        Type=[role_group(t, c) for t, c in zip(df["Title"], df["Category"], strict=True)],
        Level=df["Title"].map(job_level),
    )


def google_configured() -> bool:
    """True when secrets.toml has a filled-in [auth.google], so st.login("google") works."""
    try:
        google = st.secrets.get("auth", {}).get("google", {})
    except FileNotFoundError:  # no secrets.toml at all
        return False
    return bool(google.get("client_id")) and bool(google.get("client_secret"))


REPO = "https://github.com/Ynot1996/life200"
# Counts visits for the developer's portfolio: no cookies, no names, no stored addresses. It only
# takes visits from the live site, so nothing is counted while developing.
VISITS = "https://portfolio-cms-eosin-sigma.vercel.app/api/visits/script.js"


def support_line() -> None:
    """The last line of the sidebar on every page, pinned to the bottom left."""
    st.html(
        "<style>[data-testid='stSidebarContent'] {display: flex; flex-direction: column;}"
        "[data-testid='stSidebarUserContent'] {flex: 1; display: flex; flex-direction: column;"
        " padding-bottom: 1rem;}"
        "[data-testid='stSidebarUserContent'] > div {flex: 1; display: flex;"
        " flex-direction: column;}"
        "[data-testid='stSidebarUserContent'] > div > [data-testid='stVerticalBlock'] {flex: 1;}"
        "[data-testid='stLayoutWrapper']:has(> .st-key-support) {margin-top: auto;}</style>"
    )
    st.sidebar.container(key="visits").html(
        "<style>[data-testid='stLayoutWrapper']:has(> .st-key-visits) {position: absolute;}</style>"
        f'<script defer src="{VISITS}"></script>',
        unsafe_allow_javascript=True,
    )
    st.sidebar.container(key="support").caption(
        f"Like Life200? Support it with a [⭐ on GitHub]({REPO})."
    )


def stop_page() -> NoReturn:
    """st.stop(), but keep the sidebar's last line (anything drawn after st.stop is dropped)."""
    support_line()
    st.stop()


def signed_in() -> bool:
    return "user_id" in st.session_state


def session() -> Session:
    new: Session = get_sessionmaker()()
    return new


def user_id() -> int:
    uid: int = st.session_state["user_id"]
    return uid


AI_OFF = (
    "AI writing is invite-only on the public demo, so it stays free. "
    "Everything else works: write your own answers, track applications and interviews."
)


def ai_allowed() -> bool:
    """Whether the signed-in user may use the AI (the public demo keeps it to invited emails)."""
    return get_settings().ai_allowed_for(
        str(st.session_state.get("email", "")), bool(st.session_state.get("is_admin"))
    )


def ai_models() -> list[str]:
    """The AI models this user may pick; empty when the AI is off for them or not set up."""
    return tailor.model_choices(get_settings()) if ai_allowed() else []


def ai_writer(model: str | None = None, *, quick: bool = False) -> tuple[tailor.Writer, str] | None:
    """An AI writer for this user, or None when the AI is off for them or not set up."""
    if not ai_allowed():
        return None
    return tailor.writer_from_settings(get_settings(), model, quick=quick)


def ai_off_reason() -> str:
    return AI_OFF if not ai_allowed() else "AI is not set up: add a Gemini API key."


def _has(df: pd.DataFrame, flag: str) -> pd.Series:
    return df["Flags"].apply(lambda flags: flag in (flags or []))


def market_filters(df: pd.DataFrame, *, needs_visa: bool = True) -> pd.DataFrame:
    """Sidebar switches for each market's own rules. Visa rules are on when needs_visa."""
    markets = set(df["Market"])
    with st.sidebar:
        if "jp" in markets:
            st.markdown("**🇯🇵 Japan**")
            if st.checkbox("Hide jobs that need Japanese", value=True):
                df = df[~((df["Market"] == "jp") & _has(df, "japanese_required"))]
            if st.checkbox("Only jobs open to applicants abroad", value=needs_visa):
                df = df[(df["Market"] != "jp") | _has(df, "overseas_ok")]
        if "tw" in markets:
            st.markdown("**🇹🇼 Taiwan**")
            if st.checkbox("Hide jobs asking for a top university", value=True):
                df = df[~((df["Market"] == "tw") & _has(df, "elite_school"))]
        if "sg" in markets:
            st.markdown("**🇸🇬 Singapore**")
            if st.checkbox("Hide citizens/PR-only jobs", value=needs_visa):
                df = df[~((df["Market"] == "sg") & _has(df, "local_only"))]
            if st.checkbox("Hide pay below the Employment Pass minimum", value=needs_visa):
                df = df[~((df["Market"] == "sg") & _has(df, "below_ep"))]
            if st.checkbox("Hide jobs with no salary", value=False):
                df = df[~((df["Market"] == "sg") & _has(df, "ep_unknown"))]
    return df


def notes_text(notes: object) -> str:
    return "; ".join(notes) if isinstance(notes, list) else ""
