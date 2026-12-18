"""Schedule: one calendar of the days the user applied and their interview rounds."""

import calendar
from datetime import date
from html import escape
from pathlib import Path

import streamlit as st

from life200.services.interview import ROUND_STATUS
from life200.services.schedule import APPLIED, INTERVIEW, Event, events
from life200.ui.common import session, user_id

MONTH = "schedule_month"
INTERVIEW_PAGE = Path(__file__).with_name("interview.py")

st.html(
    """<style>
.cal {display:grid; grid-template-columns:repeat(7, minmax(0, 1fr)); gap:4px}
.cal .head {font-size:.8rem; opacity:.6; padding:0 .3rem}
.cal .day {min-height:6.5rem; border:1px solid rgba(128,128,128,.25); border-radius:.5rem;
  padding:.3rem; font-size:.78rem; overflow:hidden}
.cal .day.out {opacity:.35}
.cal .day.today {border:2px solid #ff4b4b}
.cal .num {font-weight:600; margin-bottom:.2rem}
.cal .ev {border-radius:.3rem; padding:.1rem .3rem; margin-bottom:.2rem; line-height:1.3;
  white-space:nowrap; overflow:hidden; text-overflow:ellipsis}
.cal .ev.applied {background:rgba(33,195,84,.2)}
.cal .ev.interview {background:rgba(28,131,225,.25)}
.cal .ev.past {opacity:.6}
.cal .wd {display:none}
@media (max-width: 640px) {
  .cal {grid-template-columns:1fr}
  .cal .head, .cal .day.empty, .cal .day.out {display:none}
  .cal .day {min-height:0}
  .cal .wd {display:inline}
}
</style>"""
)


def _label(e: Event) -> str:
    if e.kind == APPLIED:
        return f"Applied · {e.company}"
    clock = f"{e.at:%H:%M} " if e.at else ""
    return f"{clock}{e.company} · {e.round or 'Interview'}"


def _calendar(month: date, found: list[Event], today: date) -> str:
    by_day: dict[date, list[Event]] = {}
    for e in found:
        if e.day is not None:
            by_day.setdefault(e.day, []).append(e)
    cells = [f'<div class="head">{d}</div>' for d in calendar.day_abbr]
    for week in calendar.Calendar().monthdatescalendar(month.year, month.month):
        for day in week:
            todays = by_day.get(day, [])
            classes = ["day"]
            if day.month != month.month:
                classes.append("out")
            if day == today:
                classes.append("today")
            if not todays:
                classes.append("empty")
            chips = "".join(
                f'<div class="ev {e.kind}{" past" if day < today else ""}" '
                f'title="{escape(_label(e))} — {escape(e.role)}">{escape(_label(e))}</div>'
                for e in todays
            )
            cells.append(
                f'<div class="{" ".join(classes)}"><div class="num">'
                f'<span class="wd">{day:%a} </span>{day.day}</div>{chips}</div>'
            )
    return f'<div class="cal">{"".join(cells)}</div>'


def _shift(months: int) -> None:
    month: date = st.session_state[MONTH]
    index = month.year * 12 + month.month - 1 + months
    st.session_state[MONTH] = date(index // 12, index % 12 + 1, 1)


def _open(interview_id: int) -> None:
    """Show this interview on the Interview prep page."""
    st.session_state["new_interview"] = interview_id
    st.session_state["interview_tab"] = "My interviews"


def _row(e: Event, key: str) -> None:
    """One event as a line, with a button to its interview."""
    line = st.container(horizontal=True, vertical_alignment="center")
    when = f"{e.day:%a %d %b}" if e.day else "No date yet"
    if e.at:
        when += f", {e.at:%H:%M}"
    if e.kind == APPLIED:
        line.markdown(f":green-badge[Applied] **{when}** · {e.company} — {e.role}")
    else:
        status = ROUND_STATUS.get(e.status, e.status)
        line.markdown(
            f":blue-badge[{e.round or 'Interview'}] **{when}** · {e.company} — {e.role} · {status}"
        )
    if e.interview_id is not None:
        line.space("stretch")
        if line.button(
            "Prepare",
            key=key,
            icon=":material/record_voice_over:",
            on_click=_open,
            args=(e.interview_id,),
        ):
            st.switch_page(INTERVIEW_PAGE)


st.title("Schedule")
today = date.today()
with session() as s:
    found = events(s, user_id())

if not found:
    st.info(
        "Nothing here yet. Mark a job as applied on **My applications**, or add an interview "
        "with its applied date and round dates on **Interview prep**."
    )
    st.stop()

applied = [e for e in found if e.kind == APPLIED]
rounds = [e for e in found if e.kind == INTERVIEW]
coming = [e for e in rounds if e.day is not None and e.day >= today and e.status == "upcoming"]
undated = [e for e in rounds if e.day is None and e.status == "upcoming"]
c1, c2, c3, c4 = st.columns(4)
c1.metric("Applied", len(applied))
c2.metric(
    "Applied, last 7 days", sum(e.day is not None and (today - e.day).days < 7 for e in applied)
)
c3.metric("Interview rounds", len(rounds))
c4.metric("Coming up", len(coming))

if coming or undated:
    st.subheader("Coming up")
    for n, e in enumerate(coming):
        _row(e, f"coming_{n}")
    for n, e in enumerate(undated):
        _row(e, f"undated_{n}")
    if undated:
        st.caption("Rounds with no date yet: set one in **Round details** on Interview prep.")

st.session_state.setdefault(MONTH, today.replace(day=1))
month: date = st.session_state[MONTH]
bar = st.container(horizontal=True, vertical_alignment="center")
bar.button(
    "",
    icon=":material/chevron_left:",
    key="prev_month",
    on_click=_shift,
    args=(-1,),
    help="Previous month",
)
bar.markdown(f"#### {month:%B %Y}")
bar.button(
    "",
    icon=":material/chevron_right:",
    key="next_month",
    on_click=_shift,
    args=(1,),
    help="Next month",
)
bar.space("stretch")
if month != today.replace(day=1):
    bar.button(
        "Today",
        key="this_month",
        on_click=lambda: st.session_state.update({MONTH: today.replace(day=1)}),
    )
st.html(_calendar(month, found, today))

this_month = [
    e for e in found if e.day is not None and (e.day.year, e.day.month) == (month.year, month.month)
]
with st.expander(f"Everything in {month:%B} ({len(this_month)})", expanded=False):
    if not this_month:
        st.caption("Nothing this month.")
    for n, e in enumerate(this_month):
        _row(e, f"month_{n}")
