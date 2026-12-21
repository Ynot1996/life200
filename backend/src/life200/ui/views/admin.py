"""Admin only: the site's health, its hosting, and what the AI has cost."""

from datetime import UTC, datetime, timedelta

import streamlit as st

from life200.db.session import get_engine
from life200.services.ai_costs import usage_table
from life200.services.site_status import site_status
from life200.ui.common import session, stop_page

REPO = "https://github.com/Ynot1996/life200"
LINKS = {
    "Hosting (Streamlit Community Cloud)": (
        "https://share.streamlit.io",
        "Restart the app, read its logs, change secrets.",
    ),
    "Database (Neon)": ("https://console.neon.tech", "Storage, usage and passwords."),
    "Daily job refresh (GitHub Actions)": (
        f"{REPO}/actions/workflows/cloud.yml",
        "See the last runs, or run one now with Run workflow.",
    ),
    "Google sign-in (Google Cloud)": (
        "https://console.cloud.google.com/auth/clients",
        "Redirect addresses and publishing status.",
    ),
}

if not st.session_state.get("is_admin"):
    st.error("Admins only.")
    stop_page()


def _ago(when: datetime | None) -> str:
    if when is None:
        return "never"
    hours = (datetime.now(UTC) - when).total_seconds() / 3600
    return f"{hours:.0f}h ago" if hours < 48 else f"{hours / 24:.0f}d ago"


def site() -> None:
    with session() as s:
        status = site_status(s)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Jobs", f"{status.jobs:,}")
    c2.metric("Last new job", _ago(status.newest_job))
    c3.metric(
        "Sponsor register",
        f"{status.sponsor_register:%d %b}" if status.sponsor_register else "none",
    )
    c4.metric("Users", status.users, help=f"{status.active_users} signed in during the last 7 days")
    if status.newest_job is None or datetime.now(UTC) - status.newest_job > timedelta(days=2):
        st.warning("No new jobs for over two days: check the daily refresh below.")

    st.subheader("Cache")
    st.caption("The job list is kept for 5 minutes. Clear it to show new data straight away.")
    if st.button("Clear cache", icon=":material/refresh:"):
        st.cache_data.clear()
        st.toast("Cache cleared.")

    st.subheader("Hosting and services")
    st.caption(
        "These open each provider's own site, where you sign in. Visitors never see them. "
        "Signed in to Streamlit, you also see its owner buttons (Share, star, edit) on this "
        "site; sign out there to see Life200 as your users do."
    )
    for name, (url, what) in LINKS.items():
        line = st.container(horizontal=True, vertical_alignment="center")
        line.markdown(f"**{name}** · {what}")
        line.space("stretch")
        line.link_button("Open", url, icon=":material/open_in_new:")


def ai_costs() -> None:
    st.caption(
        "List prices in US dollars. Gemini's free tier bills $0, but this is what a paid "
        "deployment would spend. Use the average cost per application to price credits."
    )
    df = usage_table(get_engine())
    if df.empty:
        st.info("No AI calls recorded yet. Tailor an application to see its cost.")
        return

    tailor = df[df["Feature"] == "tailor"]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Applications tailored", len(tailor))
    c2.metric("Total cost", f"${df['Cost (USD)'].sum():.4f}")
    c3.metric(
        "Average per application", f"${tailor['Cost (USD)'].mean():.4f}" if len(tailor) else "-"
    )
    c4.metric("Users", df["User"].nunique())

    st.subheader("Per user")
    per_user = (
        df.groupby("User")
        .agg(
            Calls=("Model", "size"),
            Cost=("Cost (USD)", "sum"),
            Tokens_in=("Tokens in", "sum"),
            Tokens_out=("Tokens out", "sum"),
        )
        .sort_values("Cost", ascending=False)
    )
    st.dataframe(
        per_user,
        width="stretch",
        column_config={"Cost": st.column_config.NumberColumn(format="$%.4f")},
    )

    st.subheader("Per model")
    st.dataframe(
        df.groupby("Model").agg(
            Calls=("Model", "size"),
            Average=("Cost (USD)", "mean"),
            Avg_tokens_in=("Tokens in", "mean"),
            Avg_tokens_out=("Tokens out", "mean"),
        ),
        width="stretch",
        column_config={"Average": st.column_config.NumberColumn(format="$%.4f")},
    )

    st.subheader("Every call")
    st.dataframe(
        df,
        hide_index=True,
        width="stretch",
        column_config={
            "When": st.column_config.DatetimeColumn(format="D MMM HH:mm"),
            "Cost (USD)": st.column_config.NumberColumn(format="$%.5f"),
        },
    )


st.title("Admin")
site_tab, costs_tab = st.tabs(["Site", "AI costs"])
with site_tab:
    site()
with costs_tab:
    ai_costs()
