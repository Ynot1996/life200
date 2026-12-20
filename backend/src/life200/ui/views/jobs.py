from datetime import UTC, datetime, timedelta

import streamlit as st

from life200.services.roles import ROLE_GROUPS
from life200.ui import choices as welcome_step
from life200.ui.common import (
    MARKETS,
    SOURCE_CREDIT,
    SPONSOR_LABELS,
    junior_jobs,
    market_filters,
    notes_text,
    signed_in,
)

choices = welcome_step.current()
if choices is None or st.session_state.get(welcome_step.OPEN_KEY):
    welcome_step.welcome()
    st.stop()

df = junior_jobs()
st.title("Junior and intern jobs for international applicants")
st.caption(
    "Only roles whose title says junior, graduate, intern, trainee or similar (and that do not "
    "ask for more than a year of experience). Sponsor applies to UK jobs only."
)
mine, change = st.columns([3, 1], vertical_alignment="center")
mine.markdown(f"**Showing:** {choices.summary()}")
if change.button("Change", icon=":material/tune:", width="stretch"):
    st.session_state[welcome_step.OPEN_KEY] = True
    st.rerun()
if df.empty:
    st.info("No jobs yet. Run `make refresh` in the project folder, then reload.")
    st.stop()

# Filters start from the welcome choices; the visitor can still change them here.
st.session_state.setdefault("f_markets", choices.markets_or_all())
st.session_state.setdefault("f_sponsor", choices.sponsor_statuses())
st.session_state.setdefault("f_roles", choices.roles_or_all())
with st.sidebar:
    query = st.text_input("Search title or company")
    market_pick = st.multiselect(
        "Market", list(MARKETS), key="f_markets", format_func=MARKETS.__getitem__
    )
    role_pick = st.multiselect(
        "Job type", list(ROLE_GROUPS), key="f_roles", format_func=ROLE_GROUPS.__getitem__
    )
    sponsor_pick = st.multiselect(
        "Sponsor (UK)",
        list(SPONSOR_LABELS),
        key="f_sponsor",
        format_func=SPONSOR_LABELS.__getitem__,
    )
    days = st.slider("Posted within (days)", 1, 60, 30)

view = df[
    df["Market"].isin(market_pick) & df["Sponsor"].isin(sponsor_pick) & df["Type"].isin(role_pick)
]
view = market_filters(view, needs_visa=choices.needs_visa)
cutoff = datetime.now(UTC) - timedelta(days=days)
view = view[view["Posted"].isna() | (view["Posted"] >= cutoff)]
if query:
    hit = view["Title"].str.contains(query, case=False, na=False) | view["Company"].str.contains(
        query, case=False, na=False
    )
    view = view[hit]

cols = st.columns(len(MARKETS) + 1)
cols[0].metric("Shown", len(view))
for col, (code, label) in zip(cols[1:], MARKETS.items(), strict=True):
    col.metric(label, int((df["Market"] == code).sum()))

st.dataframe(
    view.assign(
        Sponsor=view["Sponsor"].map(SPONSOR_LABELS),
        Market=view["Market"].map(MARKETS),
        Type=view["Type"].map(ROLE_GROUPS),
        Notes=view["Market notes"].map(notes_text),
    ).drop(
        columns=[
            "Description",
            "Register name",
            "Level",
            "Job id",
            "Flags",
            "Market notes",
            "Category",
        ]
    ),
    hide_index=True,
    width="stretch",
    column_config={
        "Posted": st.column_config.DateColumn(format="D MMM"),
        "Salary from": st.column_config.NumberColumn(format="%d"),
        "Salary to": st.column_config.NumberColumn(format="%d"),
        "Pay per year": st.column_config.NumberColumn(format="%d"),
        "Salary estimated": st.column_config.CheckboxColumn("Est."),
        "Link": st.column_config.LinkColumn("Link", display_text="Open"),
    },
)
st.caption(
    SOURCE_CREDIT + ". Salaries are in each market's own currency. Pay per year is the top of "
    "the range; Taiwan monthly pay is multiplied by 12."
)
if signed_in():
    st.page_link("views/apply.py", label="Find my best matches and apply →", icon="🎯")
else:
    st.info(
        "**Sign in free** to get these jobs ranked for you, a tailored CV and cover letter for "
        "each in a minute, and a tracker for everything you apply to."
    )
