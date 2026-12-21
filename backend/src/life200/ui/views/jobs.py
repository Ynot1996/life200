import math
from datetime import UTC, datetime, timedelta
from urllib.parse import quote_plus

import pandas as pd
import streamlit as st

from life200.services.applications import set_status
from life200.services.job_list import (
    SORTS,
    applied_job_ids,
    is_estimate,
    mark_seen,
    salary_text,
    seen_job_ids,
    sort_jobs,
    town,
)
from life200.services.roles import LEVELS, ROLE_GROUPS
from life200.ui import choices as welcome_step
from life200.ui.common import (
    APPLY_ON,
    MARKETS,
    SOURCE_CREDIT,
    SPONSOR_FILTER,
    SPONSOR_LABELS,
    junior_jobs,
    market_filters,
    notes_text,
    session,
    signed_in,
    stop_page,
    user_id,
)
from life200.ui.welcome import welcome

PAGE_SIZE = 20
ROW_HEIGHT = 35
COLUMNS = [  # every column a visitor can show, in table order
    "Status",
    "Title",
    "Company",
    "Apply on",
    "Town",
    "Country",
    "Salary",
    "Sponsor",
    "Posted",
    "Level",
    "Type",
    "Notes",
    "Link",
]
DEFAULT_COLUMNS = [
    "Status",
    "Title",
    "Company",
    "Apply on",
    "Town",
    "Salary",
    "Sponsor",
    "Posted",
    "Link",
]
# Row colours: new jobs stand out, seen ones go plain, applied ones turn green.
STATUS_STYLE = {
    "New": "background-color: rgba(28, 131, 225, 0.12)",
    "Seen": "",
    "Applied": "background-color: rgba(33, 195, 84, 0.16)",
}

choices = welcome_step.current()
if choices is None:
    welcome()
    stop_page()

df = junior_jobs()
st.title("Job list")
if not signed_in():
    st.info(
        "**Sign in free** to get these jobs ranked for you, a tailored CV and cover letter for "
        "each in a minute, and a tracker for everything you apply to."
    )
if df.empty:
    st.info("No jobs yet. Run `make refresh` in the project folder, then reload.")
    stop_page()
df = df.assign(Town=df["Location"].map(town))

# Filters start from the welcome choices; visitors change them in the sidebar.
st.session_state.setdefault("f_markets", choices.markets_or_all())
st.session_state.setdefault("f_sponsor", choices.sponsor_statuses())
st.session_state.setdefault("f_roles", choices.roles_or_all())
st.session_state.setdefault("f_levels", choices.levels_or_all())
# "Outside UK" used to be a sponsor choice; drop it from older sessions.
st.session_state["f_sponsor"] = [x for x in st.session_state["f_sponsor"] if x in SPONSOR_FILTER]
st.session_state.setdefault("f_sort", ["Company site first", "Newest"])
with st.sidebar:
    query = st.text_input("Search title or company")
    direct_only = st.toggle(
        "Only direct company links",
        key="f_direct",
        help="Jobs taken from the employer's own careers page, so the link opens their "
        "application page. Other jobs open on the job board that listed them.",
    )
    market_pick = st.multiselect(
        "Country", list(MARKETS), key="f_markets", format_func=MARKETS.__getitem__
    )
    in_markets = df[df["Market"].isin(market_pick)]
    towns = in_markets.loc[in_markets["Town"] != "", "Town"].value_counts()
    # Keep only towns that still exist after a country is removed.
    st.session_state["f_towns"] = [t for t in st.session_state.get("f_towns", []) if t in towns]
    town_pick = st.multiselect(
        "Town or city",
        list(towns.index),
        key="f_towns",
        format_func=lambda t: f"{t} ({towns[t]})",
        placeholder="Anywhere",
    )
    level_pick = st.multiselect(
        "Level",
        list(LEVELS),
        key="f_levels",
        format_func=LEVELS.__getitem__,
        help="More levels (mid-level, senior) are coming.",
    )
    role_pick = st.multiselect(
        "Job type", list(ROLE_GROUPS), key="f_roles", format_func=ROLE_GROUPS.__getitem__
    )
    sponsor_pick = SPONSOR_FILTER
    if "gb" in market_pick:  # the Home Office register only covers UK employers
        sponsor_pick = st.multiselect(
            "UK visa sponsor",
            SPONSOR_FILTER,
            key="f_sponsor",
            format_func=SPONSOR_LABELS.__getitem__,
            help="For UK jobs only: whether the employer is on the Home Office list of "
            "licensed visa sponsors. Jobs in other countries are not affected.",
        )
    days = st.slider(
        "Posted within (days)",
        1,
        60,
        30,
        help="Jobs from employers' own sites always show: they are checked daily and removed "
        "when they close.",
    )
    sort_pick = st.multiselect(
        "Sort by",
        list(SORTS),
        key="f_sort",
        help="The first choice sorts the list; the next ones break ties. Pay is compared "
        "across countries at rough exchange rates.",
    )

view = in_markets[
    ((in_markets["Market"] != "gb") | in_markets["Sponsor"].isin(sponsor_pick))
    & in_markets["Type"].isin(role_pick)
    & in_markets["Level"].isin(level_pick)
]
if town_pick:
    view = view[view["Town"].isin(town_pick)]
view = market_filters(view, needs_visa=choices.hides_closed_jobs)
cutoff = datetime.now(UTC) - timedelta(days=days)
direct = view["Source"] == "employer"
view = view[direct | view["Posted"].isna() | (view["Posted"] >= cutoff)]
if direct_only:
    view = view[view["Source"] == "employer"]
if query:
    hit = view["Title"].str.contains(query, case=False, na=False) | view["Company"].str.contains(
        query, case=False, na=False
    )
    view = view[hit]
view = sort_jobs(view, sort_pick).reset_index(drop=True)
with st.sidebar:
    st.caption(SOURCE_CREDIT)

# ---------- Which jobs this visitor has seen or applied to ----------
st.session_state.setdefault("seen_jobs", set())
seen: set[int] = st.session_state["seen_jobs"]
applied: set[int] = set()
if signed_in():
    with session() as s:
        seen |= seen_job_ids(s, user_id())
        applied = applied_job_ids(s, user_id())

# ---------- Page of results ----------
pages = max(1, math.ceil(len(view) / PAGE_SIZE))
# A new filter or sort starts again at page 1.
signature = (len(view), tuple(view["Job id"].head(PAGE_SIZE)))
if st.session_state.get("jobs_signature") != signature:
    st.session_state["jobs_signature"], st.session_state["jobs_page"] = signature, 1
page = min(st.session_state.get("jobs_page", 1), pages)
rows = view.iloc[(page - 1) * PAGE_SIZE : page * PAGE_SIZE].reset_index(drop=True)
table_key = f"jobs_table_{hash(signature)}_{page}"

# A clicked row is read before the table is drawn, so it shows as seen straight away.
picked = None
selection = st.session_state.get(table_key)
if selection and selection.selection.rows and selection.selection.rows[0] < len(rows):
    picked = rows.iloc[selection.selection.rows[0]]
    job_id = int(picked["Job id"])
    if job_id not in seen:
        seen.add(job_id)
        if signed_in():
            with session() as s, s.begin():
                mark_seen(s, user_id(), job_id)


def _status(job_id: int) -> str:
    if job_id in applied:
        return "Applied"
    return "Seen" if job_id in seen else "New"


count, pick_columns = st.columns([3, 1], vertical_alignment="bottom")
count.metric("Jobs matching your filters", f"{len(view):,} / {len(in_markets):,}")
if len(market_pick) > 1:  # and each country's share
    count.caption(
        "  ·  ".join(
            f"{MARKETS[m]} {(view['Market'] == m).sum():,} / {(in_markets['Market'] == m).sum():,}"
            for m in market_pick
        )
    )
with pick_columns.popover("Columns", icon=":material/view_column:", width="stretch"):
    default = DEFAULT_COLUMNS + (["Country"] if len(market_pick) > 1 else [])
    shown_columns = st.multiselect(
        "Show columns", COLUMNS, default=[c for c in COLUMNS if c in default], key="f_columns"
    )
shown_columns = [c for c in COLUMNS if c in shown_columns] or ["Title"]

if view.empty:
    st.info(
        "No jobs match these filters. Try more countries, job types or days, or turn off a "
        "country rule at the bottom of the sidebar."
    )
else:
    table = pd.DataFrame(
        {
            "Status": rows["Job id"].map(_status),
            "Title": rows["Title"],
            "Company": rows["Company"],
            "Town": rows["Town"],
            "Country": rows["Market"].map(MARKETS),
            "Salary": [
                salary_text(lo, hi, market, est)
                for lo, hi, market, est in zip(
                    rows["Salary from"],
                    rows["Salary to"],
                    rows["Market"],
                    rows["Salary estimated"],
                    strict=True,
                )
            ],
            "Sponsor": rows["Sponsor"].map(SPONSOR_LABELS).where(rows["Market"] == "gb", ""),
            "Posted": rows["Posted"],
            "Level": rows["Level"].map(LEVELS),
            "Type": rows["Type"].map(ROLE_GROUPS),
            "Notes": rows["Market notes"].map(notes_text),
            "Apply on": rows["Source"].map(APPLY_ON),
            "Link": rows["Link"],
        }
    )[shown_columns]
    row_styles = [STATUS_STYLE[status] for status in rows["Job id"].map(_status)]
    styled = table.style.apply(
        lambda d: pd.DataFrame(
            [[style] * d.shape[1] for style in row_styles], index=d.index, columns=d.columns
        ),
        axis=None,
    )
    st.dataframe(
        styled,
        hide_index=True,
        width="stretch",
        height=(len(table) + 1) * ROW_HEIGHT + 3,
        row_height=ROW_HEIGHT,
        on_select="rerun",
        selection_mode="single-row",
        key=table_key,
        column_config={
            "Status": st.column_config.TextColumn(width="small"),
            "Posted": st.column_config.DateColumn(format="D MMM"),
            "Link": st.column_config.LinkColumn("Link", display_text="Open"),
        },
    )
    back, where, forward = st.columns([1, 3, 1], vertical_alignment="center")
    if back.button("Previous", icon=":material/chevron_left:", disabled=page == 1):
        st.session_state["jobs_page"] = page - 1
        st.rerun()
    first = (page - 1) * PAGE_SIZE + 1
    where.caption(
        f"Page {page} of {pages} · jobs {first}-{first + len(rows) - 1} of {len(view):,} · "
        "click a row for details"
    )
    if forward.button(
        "Next", icon=":material/chevron_right:", icon_position="right", disabled=page == pages
    ):
        st.session_state["jobs_page"] = page + 1
        st.rerun()

# ---------- Details of the clicked job ----------
if picked is not None:
    job_id = int(picked["Job id"])
    with st.container(border=True):
        st.subheader(str(picked["Title"]))
        facts = [
            str(picked["Company"] or ""),
            picked["Town"],
            MARKETS[picked["Market"]],
            salary_text(
                picked["Salary from"],
                picked["Salary to"],
                picked["Market"],
                picked["Salary estimated"],
            ),
        ]
        if picked["Market"] == "gb":
            facts.append(SPONSOR_LABELS.get(picked["Sponsor"], ""))
        st.caption(" · ".join(f for f in facts if f))
        if is_estimate(picked["Salary estimated"]):
            st.caption(
                "The ad gives no salary; this is an estimate by [Adzuna Jobsworth]"
                '(https://www.adzuna.co.uk/jobs/salary-predictor.html "Salary estimate powered '
                'by Adzuna Jobsworth").'
            )
        notes = notes_text(picked["Market notes"])
        if notes:
            st.caption(notes)
        description = str(picked["Description"] or "")
        if description:
            st.write(description[:700] + ("…" if len(description) > 700 else ""))
        open_ad, find, mark = st.columns(3)
        company = str(picked["Company"] or "")
        if picked["Source"] == "employer":
            open_ad.link_button(
                f"Apply on {company}'s site",
                str(picked["Link"]),
                type="primary",
                icon=":material/open_in_new:",
            )
        else:
            board = APPLY_ON.get(picked["Source"], "the job board")
            open_ad.link_button(
                f"Open on {board}", str(picked["Link"]), icon=":material/open_in_new:"
            )
            if company and picked["Sponsor"] != "agency":  # an agency hides the real employer
                find.link_button(
                    "Find it on the company's site",
                    "https://www.google.com/search?q="
                    + quote_plus(f"{company} careers {picked['Title']}"),
                    icon=":material/search:",
                    help="Searches the web for this job on the company's own careers page.",
                )
        if signed_in():
            if job_id in applied:
                mark.success("You applied to this job.", icon=":material/check:")
            elif mark.button("I applied", icon=":material/task_alt:"):
                with session() as s, s.begin():
                    set_status(s, user_id(), job_id, "applied")
                st.rerun()
        else:
            mark.caption("Sign in to keep track of the jobs you apply to.")
