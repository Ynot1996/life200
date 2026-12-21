"""Life200 (Streamlit).

Anyone can search jobs. Signing in (Google, or a password for admins) adds: your profile,
matched jobs with tailored CVs and cover letters, and an application tracker.

Run from the project folder:  make app
Google sign-in needs backend/.streamlit/secrets.toml (see docs/setup.md).
"""

import os
import sys
import time
from pathlib import Path

import streamlit as st

_LOADED_AT = "LIFE200_CODE_LOADED_AT"  # kept in the process environment, not in this file


def _forget_stale_code() -> None:
    """Make this run import Life200's code again if a file changed since it was imported.

    Streamlit keeps imported modules for the life of the server. After a deploy (or an edit
    to services/ or db/) the old copies stay in memory next to new files, which crashed the
    live site. Removing them from sys.modules makes the imports below load the new code.
    """
    loaded_at = os.environ.get(_LOADED_AT)
    package = str(Path(__file__).resolve().parents[1])
    names = [n for n in sys.modules if n == "life200" or n.startswith("life200.")]
    files = [getattr(sys.modules[n], "__file__", None) or "" for n in names]
    if loaded_at is None:
        # First check in this process. Code imported before it (a server started before this
        # check existed) is of unknown age, so load it again once.
        stale = bool(names)
    else:
        stale = any(
            f.startswith(package)
            and Path(f).exists()
            and Path(f).stat().st_mtime > float(loaded_at)
            for f in files
        )
    if stale:
        for name in names:
            sys.modules.pop(name, None)
    if stale or loaded_at is None:
        os.environ[_LOADED_AT] = str(time.time())


_forget_stale_code()

from life200.services.auth import authenticate, sign_in_with_google  # noqa: E402
from life200.ui.common import google_configured, session  # noqa: E402

REPO = "https://github.com/Ynot1996/life200"
st.set_page_config(
    page_title="Life200 — junior jobs for international applicants",
    page_icon="🔎",
    layout="wide",
    # Our own menu items. With toolbarMode "minimal" these, plus the theme picker, are all the
    # menu shows.
    menu_items={
        "About": (
            "**Life200** helps international applicants find junior and intern jobs in the UK, "
            "Singapore, Japan and Taiwan, and prepare their applications and interviews.\n\n"
            f"Like it? Support the project with a ⭐ on [GitHub]({REPO})."
        ),
        "Report a bug": f"{REPO}/issues/new",
    },
)


def _sync_google_user() -> None:
    """After Google sign-in, find or create the account and remember its id."""
    if "user_id" in st.session_state or not google_configured() or not st.user.is_logged_in:
        return
    email = str(st.user.get("email") or "")
    if not email or st.user.get("email_verified") is False:
        st.error("Google did not share a verified email, so we cannot sign you in.")
        return
    with session() as s, s.begin():
        user = sign_in_with_google(s, email, st.user.get("name"))  # type: ignore[arg-type]
        st.session_state["user_id"], st.session_state["email"] = user.id, user.email
        st.session_state["is_admin"] = user.is_admin


def sign_in_page() -> None:
    st.title("Sign in")
    st.markdown(
        "Free account: save your profile once, get jobs matched to you, and a tailored CV and "
        "cover letter for each one in a minute. Track every application in one place."
    )
    st.caption(
        "We keep your profile and applications in Life200's database and use only your name "
        "and email from Google. AI writing is invite-only for now."
    )
    if google_configured():
        if st.button("Continue with Google", type="primary", icon=":material/login:"):
            st.login("google")
    else:
        st.info("Google sign-in is not set up yet (see docs/setup.md).")
    with st.expander("Admin sign-in with email and password"), st.form("login"):
        email = st.text_input("Email")
        password = st.text_input("Password", type="password")
        if st.form_submit_button("Sign in"):
            with session() as s, s.begin():
                user = authenticate(s, email, password)
                if user is not None:
                    st.session_state["user_id"], st.session_state["email"] = user.id, user.email
            if user is None:
                st.error("Wrong email or password.")
            else:
                st.rerun()


def sign_out() -> None:
    st.session_state.clear()
    if google_configured() and st.user.is_logged_in:
        st.logout()
    st.rerun()


_sync_google_user()
signed_in = "user_id" in st.session_state

find_jobs = st.Page(
    "views/jobs.py", title="Find jobs", icon=":material/travel_explore:", default=not signed_in
)
if signed_in:
    pages = [
        st.Page("views/apply.py", title="Matches and apply", icon=":material/bolt:", default=True),
        find_jobs,
        st.Page("views/life.py", title="My profile", icon=":material/badge:"),
        st.Page("views/tracker.py", title="My applications", icon=":material/view_kanban:"),
        st.Page("views/schedule.py", title="Schedule", icon=":material/calendar_month:"),
        st.Page("views/interview.py", title="Interview prep", icon=":material/record_voice_over:"),
    ]
    if st.session_state.get("is_admin"):
        pages.append(
            st.Page("views/admin.py", title="Admin", icon=":material/admin_panel_settings:")
        )
else:
    pages = [find_jobs, st.Page(sign_in_page, title="Sign in", icon=":material/login:")]

if signed_in:
    with st.sidebar:
        st.caption(f"Signed in as {st.session_state['email']}")
        if st.button("Sign out"):
            sign_out()

try:
    st.navigation(pages).run()
finally:  # also when a page stops early, so the line is always at the bottom of the sidebar
    st.sidebar.caption(f"Like Life200? Support it with a [⭐ on GitHub]({REPO}).")
