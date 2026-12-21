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
VISA = {"yes", "no"}  # needs UK visa sponsorship?


@dataclass(frozen=True)
class Choices:
    markets: tuple[str, ...] = ()  # empty means every market
    visa: str | None = None  # "yes", "no", or None when not answered
    roles: tuple[str, ...] = ()  # empty means every job type
    levels: tuple[str, ...] = ()  # empty means every level

    @property
    def needs_visa(self) -> bool:
        return self.visa == "yes"

    @property
    def hides_closed_jobs(self) -> bool:
        """Start with the Singapore and Japan rules on (no citizens-only jobs and so on).

        The visa question is only about the UK, so picking a country is enough. Someone who
        skipped asked to see everything.
        """
        return self.needs_visa or bool(self.markets)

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
