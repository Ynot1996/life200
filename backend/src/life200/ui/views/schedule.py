"""Schedule: one calendar of the days the user applied and their interview rounds.

Click a day to see what is on it, pick one, and see and edit its key details.
"""

import calendar
from datetime import date
from html import escape
from pathlib import Path

import streamlit as st

from life200.db.models import JobPostingRow
from life200.services.applications import STATUSES, get_application, set_applied_on, set_status
from life200.services.interview import (
    ROUND_STATUS,
    get_interview,
    list_rounds,
    save_interview,
    save_round,
)
from life200.services.schedule import APPLIED, INTERVIEW, Event, events, prep
from life200.ui.common import session, stop_page, user_id

MONTH = "schedule_month"
OPEN = "schedule_open"  # (title, events) shown in the pop-up
PICKED = "schedule_picked"  # the event whose details are shown
INTERVIEW_PAGE = Path(__file__).with_name("interview.py")

st.html(
    """<style>
[class*="st-key-cal_"] {min-height:6.5rem; border:1px solid rgba(128,128,128,.25);
  border-radius:.5rem; padding:.3rem; position:relative; gap:0; overflow:hidden}
[class*="st-key-cal_out"] {opacity:.35}
[class*="st-key-cal_today"] {border:2px solid #ff4b4b}
[class*="st-key-cal_"]:has(button):hover {border-color:#ff4b4b; background:rgba(255,75,75,.06)}
[class*="st-key-day_"] {position:absolute; inset:0; z-index:2}
[class*="st-key-day_"] div, [class*="st-key-day_"] button {width:100%; height:100%}
[class*="st-key-day_"] button {opacity:0; cursor:pointer}
.cell {font-size:.78rem}
.cell .num {font-weight:600; margin-bottom:.2rem}
.cell .ev {border-radius:.3rem; padding:.1rem .3rem; margin-bottom:.2rem; line-height:1.3;
  white-space:nowrap; overflow:hidden; text-overflow:ellipsis}
.cell .ev.applied {background:rgba(33,195,84,.2)}
.cell .ev.interview {background:rgba(28,131,225,.25)}
.cell .ev.past {opacity:.6}
.cell .more {opacity:.7}
.cell .wd {display:none}
@media (max-width: 640px) {
  .st-key-weekdays, [class*="st-key-cal_out"], [class*="st-key-cal_"][class*="_e_"],
  [data-testid="stColumn"]:has([class*="st-key-cal_out"]),
  [data-testid="stColumn"]:has([class*="st-key-cal_"][class*="_e_"]) {display:none}
  [data-testid="stHorizontalBlock"]:has([class*="st-key-cal_"]) {gap:0}
  [class*="st-key-cal_"] {min-height:0}
  .cell .wd {display:inline}
}
</style>"""
)


def _label(e: Event) -> str:
    if e.kind == APPLIED:
        return f"Applied · {e.company}"
    clock = f"{e.at:%H:%M} " if e.at else ""
    return f"{clock}{e.company} · {e.round or 'Interview'}"


def _when(e: Event) -> str:
    when = f"{e.day:%a %d %b}" if e.day else "No date yet"
    return f"{when}, {e.at:%H:%M}" if e.at else when


def _cell(day: date, todays: list[Event], today: date, shown: int = 3) -> str:
    chips = "".join(
        f'<div class="ev {e.kind}{" past" if day < today else ""}">{escape(_label(e))}</div>'
        for e in todays[:shown]
    )
    if len(todays) > shown:
        chips += f'<div class="more">+{len(todays) - shown} more</div>'
    return (
        f'<div class="cell"><div class="num"><span class="wd">{day:%a} </span>{day.day}</div>'
        f"{chips}</div>"
    )


def _show(title: str, todays: list[Event], picked: Event | None = None) -> None:
    """Open the pop-up: a list to pick from, or straight to the details of one."""
    st.session_state[OPEN] = (title, todays)
    st.session_state[PICKED] = picked or (todays[0] if len(todays) == 1 else None)


def _close() -> None:
    st.session_state.pop(OPEN, None)
    st.session_state.pop(PICKED, None)


def _calendar(month: date, found: list[Event], today: date) -> None:
    by_day: dict[date, list[Event]] = {}
    for e in found:
        if e.day is not None:
            by_day.setdefault(e.day, []).append(e)
    with st.container(key="weekdays"):
        for col, name in zip(st.columns(7, gap="small"), calendar.day_abbr, strict=True):
            col.caption(name)
    for week in calendar.Calendar().monthdatescalendar(month.year, month.month):
        for col, day in zip(st.columns(7, gap="small"), week, strict=True):
            todays = by_day.get(day, [])
            place = "out" if day.month != month.month else "today" if day == today else "in"
            with col.container(key=f"cal_{place}_{'f' if todays else 'e'}_{day:%Y%m%d}"):
                st.html(_cell(day, todays, today))
                if todays:
                    st.button(
                        f"Open {day:%d %B}",
                        key=f"day_{day:%Y%m%d}",
                        on_click=_show,
                        args=(f"{day:%A} {day.day} {day:%B}", todays),
                    )


def _shift(months: int) -> None:
    month: date = st.session_state[MONTH]
    index = month.year * 12 + month.month - 1 + months
    st.session_state[MONTH] = date(index // 12, index % 12 + 1, 1)


def _to_interview(interview_id: int) -> None:
    """Show this interview on the Interview prep page."""
    _close()
    st.session_state["new_interview"] = interview_id
    st.session_state["interview_tab"] = "My interviews"


def _prepare_button(e: Event, key: str) -> None:
    if e.interview_id is not None and st.button(
        "Prepare",
        key=key,
        icon=":material/record_voice_over:",
        on_click=_to_interview,
        args=(e.interview_id,),
    ):
        st.switch_page(INTERVIEW_PAGE)


def _row(e: Event, key: str) -> None:
    """One event as a line: click it for details, or go and prepare."""
    line = st.container(horizontal=True, vertical_alignment="center")
    if e.kind == APPLIED:
        text = f":green-badge[Applied] **{_when(e)}** · {e.company} — {e.role}"
    else:
        status = ROUND_STATUS.get(e.status, e.status)
        text = f":blue-badge[{e.round or 'Interview'}] **{_when(e)}** · {e.company} · {status}"
    line.button(text, key=f"see_{key}", type="tertiary", on_click=_show, args=(_when(e), [e], e))
    line.space("stretch")
    with line:
        _prepare_button(e, key)


# ---------- the pop-up ----------


def _save_round(e: Event) -> None:
    assert e.round_id is not None
    assert e.interview_id is not None
    k = f"{e.round_id}"
    with session() as s, s.begin():
        save_round(
            s,
            user_id(),
            e.interview_id,
            e.round_id,
            name=st.session_state[f"s_name_{k}"].strip() or "Round",
            on=st.session_state[f"s_on_{k}"],
            at=st.session_state[f"s_at_{k}"],
            status=st.session_state[f"s_status_{k}"],
            notes=st.session_state[f"s_notes_{k}"],
        )
        save_interview(s, user_id(), e.interview_id, applied_on=st.session_state[f"s_applied_{k}"])
    _close()
    st.toast("Saved.")


def _save_interview(e: Event) -> None:
    assert e.interview_id is not None
    k = f"i{e.interview_id}"
    with session() as s, s.begin():
        save_interview(
            s,
            user_id(),
            e.interview_id,
            company=st.session_state[f"s_company_{k}"].strip(),
            role=st.session_state[f"s_role_{k}"].strip(),
            applied_on=st.session_state[f"s_applied_{k}"],
            notes=st.session_state[f"s_notes_{k}"],
        )
    _close()
    st.toast("Saved.")


def _save_application(e: Event) -> None:
    assert e.job_id is not None
    k = f"j{e.job_id}"
    with session() as s, s.begin():
        set_status(s, user_id(), e.job_id, st.session_state[f"s_status_{k}"])
        set_applied_on(s, user_id(), e.job_id, st.session_state[f"s_applied_{k}"])
    _close()
    st.toast("Saved.")


def _rounds_summary(interview_id: int) -> None:
    with session() as s:
        rounds = list_rounds(s, user_id(), interview_id)
        lines = []
        for r in rounds:
            p = prep(s, user_id(), r.id)
            when = f"{r.on:%a %d %b}" if r.on else "no date"
            if r.at:
                when += f" {r.at:%H:%M}"
            lines.append(
                f"- **{r.name}** · {when} · {ROUND_STATUS.get(r.status, r.status)} · "
                f"{p.ready}/{p.practice} answers ready"
                + (f" · {p.real} real questions" if p.real else "")
            )
    st.markdown("**All rounds**\n\n" + ("\n".join(lines) or "No rounds yet."))


def _round_details(e: Event) -> None:
    assert e.round_id is not None
    assert e.interview_id is not None
    with session() as s:
        row = get_interview(s, user_id(), e.interview_id)
        p = prep(s, user_id(), e.round_id)
        rounds = {r.id: r for r in list_rounds(s, user_id(), e.interview_id)}
        if row is None or e.round_id not in rounds:
            st.warning("This round no longer exists.")
            return
        r = rounds[e.round_id]
        applied_on, notes = row.applied_on, r.notes
    st.markdown(f"### {e.company}\n{e.role}")
    a, b, c = st.columns(3)
    a.metric("Applied on", f"{applied_on:%d %b %Y}" if applied_on else "—")
    b.metric("Answers ready", f"{p.ready}/{p.practice}")
    c.metric("Real questions", p.real)
    if len(rounds) > 1:
        _rounds_summary(e.interview_id)
    k = f"{e.round_id}"
    with st.form(f"s_round_{k}", border=False):
        st.text_input("Round", r.name, key=f"s_name_{k}")
        a, b, c = st.columns(3)
        a.date_input("Date", r.on, key=f"s_on_{k}", format="DD/MM/YYYY")
        b.time_input("Time", r.at, key=f"s_at_{k}", step=300)
        statuses: list[str] = [*ROUND_STATUS]
        c.selectbox(
            "Status",
            statuses,
            index=statuses.index(r.status) if r.status in statuses else 0,
            format_func=lambda v: ROUND_STATUS[v],
            key=f"s_status_{k}",
        )
        st.date_input("Applied on", applied_on, key=f"s_applied_{k}", format="DD/MM/YYYY")
        st.text_area(
            "Notes", notes, height=90, placeholder="How it went, who you met", key=f"s_notes_{k}"
        )
        st.form_submit_button("Save", type="primary", on_click=_save_round, args=(e,))


def _interview_details(e: Event) -> None:
    assert e.interview_id is not None
    with session() as s:
        row = get_interview(s, user_id(), e.interview_id)
        if row is None:
            st.warning("This interview no longer exists.")
            return
        company, role, applied_on, notes = row.company, row.role, row.applied_on, row.notes
    _rounds_summary(e.interview_id)
    k = f"i{e.interview_id}"
    with st.form(f"s_interview_{k}", border=False):
        a, b = st.columns(2)
        a.text_input("Company", company, key=f"s_company_{k}")
        b.text_input("Role", role, key=f"s_role_{k}")
        st.date_input("Applied on", applied_on, key=f"s_applied_{k}", format="DD/MM/YYYY")
        st.text_area("Notes", notes, height=90, key=f"s_notes_{k}")
        st.form_submit_button("Save", type="primary", on_click=_save_interview, args=(e,))


def _application_details(e: Event) -> None:
    assert e.job_id is not None
    with session() as s:
        app = get_application(s, user_id(), e.job_id)
        job = s.get(JobPostingRow, e.job_id)
        if app is None or job is None:
            st.warning("This application no longer exists.")
            return
        status, url = app.status, job.url
    st.markdown(f"### {e.company}\n{e.role}")
    if url:
        st.link_button("Job advert", url, icon=":material/open_in_new:")
    k = f"j{e.job_id}"
    with st.form(f"s_app_{k}", border=False):
        a, b = st.columns(2)
        a.selectbox(
            "Status",
            STATUSES,
            index=STATUSES.index(status),
            format_func=str.title,
            key=f"s_status_{k}",
        )
        b.date_input("Applied on", e.day, key=f"s_applied_{k}", format="DD/MM/YYYY")
        st.form_submit_button("Save", type="primary", on_click=_save_application, args=(e,))


def _details(e: Event) -> None:
    if e.kind == INTERVIEW:
        _round_details(e)
    elif e.interview_id is not None:
        st.markdown(f"### {e.company}\n{e.role}")
        _interview_details(e)
    else:
        _application_details(e)
    _prepare_button(e, "dialog_prepare")


def _pick(e: Event) -> None:
    st.session_state[PICKED] = e


def _back() -> None:
    st.session_state[PICKED] = None


def _popup_body() -> None:
    # Clicks in a pop-up rerun only the pop-up, with the arguments it was opened with,
    # so read what to show from the session each time.
    if OPEN not in st.session_state:  # just saved: close and redraw the whole page
        st.rerun()
    title, todays = st.session_state[OPEN]
    picked: Event | None = st.session_state.get(PICKED)
    if picked is None:
        st.caption(f"{len(todays)} things on this day. Pick one to see its details.")
        for n, e in enumerate(todays):
            label = (
                f":green-badge[Applied] {e.company} — {e.role}"
                if e.kind == APPLIED
                else f":blue-badge[{e.round or 'Interview'}] {_when(e)} · {e.company} · "
                f"{ROUND_STATUS.get(e.status, e.status)}"
            )
            st.button(label, key=f"pick_{n}", width="stretch", on_click=_pick, args=(e,))
        return
    if len(todays) > 1:
        st.button(
            f"All on {title}",
            key="back",
            icon=":material/arrow_back:",
            type="tertiary",
            on_click=_back,
        )
    _details(picked)


def _popup() -> None:
    title = st.session_state[OPEN][0]
    st.dialog(title, width="large", on_dismiss=_close)(_popup_body)()


# ---------- the page ----------

st.title("Schedule")
today = date.today()
with session() as s:
    found = events(s, user_id())

if not found:
    st.info(
        "Nothing here yet. Mark a job as applied on **My applications**, or add an interview "
        "with its applied date and round dates on **Interview prep**."
    )
    stop_page()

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
        st.caption("Rounds with no date yet: click one to set its date.")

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
st.caption("Click a day to see what's on it.")
_calendar(month, found, today)

this_month = [
    e for e in found if e.day is not None and (e.day.year, e.day.month) == (month.year, month.month)
]
with st.expander(f"Everything in {month:%B} ({len(this_month)})", expanded=False):
    if not this_month:
        st.caption("Nothing this month.")
    for n, e in enumerate(this_month):
        _row(e, f"month_{n}")

if OPEN in st.session_state:
    _popup()
