"""The welcome flow on a first visit: one question per screen, answered by tapping cards.

Answers build up in the session under `w_*` keys and are saved as Choices at the end.
"""

from collections.abc import Callable

import streamlit as st

from life200.services.roles import FIELDS, LEVELS, ROLE_GROUPS
from life200.ui.choices import Choices, save
from life200.ui.common import MARKETS

VISA_CARDS = {
    "yes": (":material/badge:", "Yes, I need sponsorship", "Only employers licensed to sponsor"),
    "no": (":material/check_circle:", "No, I can already work in the UK", "Show every employer"),
}
LEVEL_CARDS = {
    "intern": (":material/school:", "Internships, placements, a year in industry"),
    "junior": (":material/rocket_launch:", "First full-time jobs, trainee and graduate roles"),
}

_CSS = """<style>
.st-key-welcome {max-width: 720px; margin: 2vh auto 0;}
.st-key-welcome h2 {padding: 12px 0 4px;}
.st-key-welcome_nav {margin-top: 16px;}
.st-key-welcome [class*="st-key-card_"] button {
  min-height: 112px; padding: 16px; border-radius: 16px;
  border: 1.5px solid rgba(128, 128, 128, .28); background: rgba(128, 128, 128, .07);
  transition: border-color .15s, background .15s, transform .15s;}
.st-key-welcome [class*="st-key-card_"] button:hover {
  border-color: rgba(255, 75, 75, .6); color: inherit; transform: translateY(-2px);}
.st-key-welcome [class*="st-key-card_on_"] button {
  border-color: #ff4b4b; background: rgba(255, 75, 75, .13); color: inherit;}
.st-key-welcome [class*="st-key-card_"] button span[data-has-shortcut] {
  display: flex; flex-direction: column; gap: 10px; align-items: center;}
.st-key-welcome [data-testid="stProgressBarTrack"] > div {
  background-color: #ff4b4b;}
.st-key-welcome [class*="st-key-card_"] button [data-testid="stIconEmoji"],
.st-key-welcome [class*="st-key-card_"] button [data-testid="stIconMaterial"] {
  font-size: 30px; line-height: 1;}
@media (max-width: 640px) {  /* two cards a row, so Continue stays on screen */
  .st-key-welcome [data-testid="stColumn"] {flex: 1 1 calc(50% - 1rem); min-width: 0; width: auto;}}
</style>"""


def _toggle(key: str, value: str) -> None:
    picked: list[str] = st.session_state[key]
    st.session_state[key] = (
        [p for p in picked if p != value] if value in picked else [*picked, value]
    )


def _choose(key: str, value: str) -> None:
    st.session_state[key] = [value]


def _card(
    key: str, value: str, icon: str, label: str, on_click: Callable[[str, str], None] = _toggle
) -> None:
    """A large button that stays highlighted while its value is picked."""
    state = "on" if value in st.session_state[key] else "off"
    with st.container(key=f"card_{state}_{key}_{value}"):
        st.button(
            label,
            key=f"{key}_{value}",
            icon=icon,
            width="stretch",
            on_click=on_click,
            args=(key, value),
        )


def _go(step: int) -> None:
    st.session_state["w_step"] = step


def _where() -> None:
    st.header("Where do you want to work?", anchor=False)
    st.caption("Pick one or more.")
    for col, (code, label) in zip(st.columns(len(MARKETS)), MARKETS.items(), strict=True):
        flag, name = label.split(" ", 1)
        with col:
            _card("w_markets", code, flag, name)


def _visa() -> None:
    st.header("Do you need UK visa sponsorship?", anchor=False)
    st.caption(
        "To hire you on a Skilled Worker visa, a UK employer must be on the Home Office list of "
        "licensed sponsors. We check every UK job against that list."
    )
    for col, (code, (icon, label, note)) in zip(st.columns(2), VISA_CARDS.items(), strict=True):
        with col:
            _card("w_visa", code, icon, f"**{label}**  \n{note}", _choose)


def _field() -> None:
    st.header("What kind of work?", anchor=False)
    st.caption("Pick one or more fields, or none to see them all.")
    for col, (code, (icon, label, _)) in zip(st.columns(len(FIELDS)), FIELDS.items(), strict=True):
        with col:
            _card("w_fields", code, icon, label)
    subtopics: dict[str, list[str]] = st.session_state["w_subtopics"]
    for code, (_, label, roles) in FIELDS.items():
        if code not in st.session_state["w_fields"]:
            continue
        key = f"w_pills_{code}"
        # Streamlit forgets a widget that was not on screen, so its picks are kept apart.
        st.session_state.setdefault(key, subtopics.get(code, roles))
        subtopics[code] = st.pills(
            f"**{label}**: untap what you don't want",
            roles,
            selection_mode="multi",
            format_func=ROLE_GROUPS.__getitem__,
            key=key,
        )


def _level() -> None:
    st.header("What level?", anchor=False)
    st.caption("Pick one or both.")
    for col, (code, (icon, note)) in zip(st.columns(2), LEVEL_CARDS.items(), strict=True):
        with col:
            _card("w_levels", code, icon, f"**{LEVELS[code]}**  \n{note}")


def _answers() -> Choices:
    """What was picked. Everything (or nothing) picked is stored as no preference."""
    state = st.session_state
    roles = {
        role
        for code in state["w_fields"]
        # A field with every subtopic untapped still counts as the whole field.
        for role in (state["w_subtopics"].get(code) or FIELDS[code][2])
    }
    if len(roles) == len(ROLE_GROUPS) - 1:  # all but "other"
        roles = set()
    levels = state["w_levels"] if len(state["w_levels"]) < len(LEVELS) else []
    return Choices(
        markets=tuple(m for m in MARKETS if m in state["w_markets"]),
        visa=state["w_visa"][0] if state["w_visa"] and "gb" in state["w_markets"] else None,
        roles=tuple(r for r in ROLE_GROUPS if r in roles),
        levels=tuple(levels),
    )


def welcome() -> None:
    """Show the current question. Saves the choices and reruns at the end, or on skip."""
    state = st.session_state
    for key in ("w_markets", "w_visa", "w_fields"):
        state.setdefault(key, [])
    state.setdefault("w_levels", list(LEVELS))
    state.setdefault("w_subtopics", {})

    # The visa question is about the UK, so it only comes up for people who picked the UK.
    steps = [_where, *([_visa] if "gb" in state["w_markets"] else []), _field, _level]
    step = min(state.get("w_step", 0), len(steps) - 1)
    question, last = steps[step], step == len(steps) - 1

    st.html(_CSS)
    with st.container(key="welcome", gap="small"):
        st.caption(f"Welcome to Life200  ·  Step {step + 1} of {len(steps)}")
        st.progress((step + 1) / len(steps))
        question()
        with st.container(key="welcome_nav", horizontal=True, vertical_alignment="center"):
            if step:
                st.button("Back", key="w_back", on_click=_go, args=(step - 1,))
            if last:
                if st.button("Show my jobs", key="w_done", type="primary"):
                    save(_answers())
                    st.rerun()
            else:
                waiting = (question is _where and not state["w_markets"]) or (
                    question is _visa and not state["w_visa"]
                )
                st.button(
                    "Continue",
                    key="w_next",
                    type="primary",
                    disabled=waiting,
                    on_click=_go,
                    args=(step + 1,),
                )
            if st.button("Skip, show me everything", key="w_skip", type="tertiary"):
                save(Choices())
                st.rerun()
