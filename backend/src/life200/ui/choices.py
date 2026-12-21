"""The welcome step: what a visitor is looking for, so Find jobs shows the right jobs first.

Choices live in the session, and in the address bar (?m=gb,sg&visa=yes&r=data&l=intern) so they
survive a refresh and a shared link opens with the same filters.
"""

from dataclasses import dataclass

import streamlit as st

from life200.services.roles import LEVELS, ROLE_GROUPS
from life200.ui.common import MARKETS

KEY = "choices"
FILTER_KEYS = ("f_markets", "f_sponsor", "f_roles", "f_towns", "f_levels")
VISA = {"yes": "Yes, I need a visa sponsor", "no": "No, I can already work there"}


@dataclass(frozen=True)
class Choices:
    markets: tuple[str, ...] = ()  # empty means every market
    visa: str | None = None  # "yes", "no", or None when not answered
    roles: tuple[str, ...] = ()  # empty means every job type
    levels: tuple[str, ...] = ()  # empty means every level

    @property
    def needs_visa(self) -> bool:
        return self.visa == "yes"

    def markets_or_all(self) -> list[str]:
        return list(self.markets) or list(MARKETS)

    def roles_or_all(self) -> list[str]:
        return list(self.roles) or list(ROLE_GROUPS)

    def levels_or_all(self) -> list[str]:
        return list(self.levels) or list(LEVELS)

    def sponsor_statuses(self) -> list[str]:
        """For UK jobs. Needs a visa: only employers that can sponsor; else all but paid courses."""
        if self.needs_visa:
            return ["licensed", "likely"]
        return ["licensed", "likely", "agency", "not_found", "unknown"]

    def as_query(self) -> dict[str, str]:
        query = {
            "m": ",".join(self.markets),
            "visa": self.visa or "",
            "r": ",".join(self.roles),
            "l": ",".join(self.levels),
        }
        return {k: v for k, v in query.items() if v}


def _pick(raw: str | None, allowed: dict[str, str]) -> tuple[str, ...]:
    return tuple(x for x in (raw or "").split(",") if x in allowed)


def from_query(params: dict[str, str]) -> Choices | None:
    """Choices from the address bar, or None if it has none."""
    if not {"m", "visa", "r", "l", "all"} & set(params):
        return None
    visa = params.get("visa")
    return Choices(
        markets=_pick(params.get("m"), MARKETS),
        visa=visa if visa in VISA else None,
        roles=_pick(params.get("r"), ROLE_GROUPS),
        levels=_pick(params.get("l"), LEVELS),
    )


def current() -> Choices | None:
    """This visitor's choices, or None if they have not seen the welcome step yet."""
    if KEY not in st.session_state:
        found = from_query(st.query_params.to_dict())
        if found is None:
            return None
        st.session_state[KEY] = found
    choices: Choices = st.session_state[KEY]
    return choices


def save(choices: Choices) -> None:
    st.session_state[KEY] = choices
    for key in FILTER_KEYS:  # so the sidebar filters start again from the new choices
        st.session_state.pop(key, None)
    st.query_params.clear()
    st.query_params.update(choices.as_query() or {"all": "1"})


def welcome() -> None:
    """Four quick questions, or skip. Calls st.rerun() once the visitor answers."""
    before = st.session_state.get(KEY) or Choices()
    st.title("Welcome to Life200")
    st.markdown(
        "Intern, junior and graduate jobs for international applicants. Four quick questions "
        "so we show you the right jobs first. You can change them any time in the sidebar."
    )
    with st.form("welcome", border=False):
        markets = st.pills(
            "**1. Where do you want to work?** Pick one or more.",
            list(MARKETS),
            selection_mode="multi",
            default=list(before.markets),
            format_func=MARKETS.__getitem__,
        )
        visa = st.radio(
            "**2. Do you need a visa to work there?**",
            list(VISA),
            index=list(VISA).index(before.visa) if before.visa else None,
            format_func=VISA.__getitem__,
            help="If yes, we hide UK employers that cannot sponsor a visa and jobs elsewhere "
            "that are for citizens only or pay too little for a work pass.",
        )
        roles = st.pills(
            "**3. What kind of job?** Pick one or more.",
            [r for r in ROLE_GROUPS if r != "other"],
            selection_mode="multi",
            default=[r for r in before.roles if r != "other"],
            format_func=ROLE_GROUPS.__getitem__,
        )
        levels = st.pills(
            "**4. What level?** Pick one or both.",
            list(LEVELS),
            selection_mode="multi",
            default=list(before.levels) or list(LEVELS),
            format_func=LEVELS.__getitem__,
            help="More levels (mid-level, senior) are coming.",
        )
        show, skip = st.columns([1, 3], vertical_alignment="center")
        if show.form_submit_button("Show my jobs", type="primary"):
            # Both levels picked is the same as no preference.
            chosen_levels = () if set(levels) == set(LEVELS) else tuple(levels)
            save(Choices(tuple(markets), visa, tuple(roles), chosen_levels))
            st.rerun()
        if skip.form_submit_button("Skip, show me everything", type="tertiary"):
            save(Choices())
            st.rerun()
