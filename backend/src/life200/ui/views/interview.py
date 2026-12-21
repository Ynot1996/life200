"""Interview prep: common questions by category, and questions for each company's interview."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from html import escape
from typing import Any

import pandas as pd
import streamlit as st

from life200.core.config import get_settings
from life200.db.models import InterviewRoundRow, InterviewRow, JobPostingRow
from life200.services.ai_costs import record
from life200.services.applications import list_applications
from life200.services.interview import (
    DEFAULT_CATEGORY,
    DEFAULT_QUESTIONS,
    GENERAL_QUESTIONS,
    LENGTHS,
    OTHER,
    PRACTICE,
    REAL,
    ROUND_NAMES,
    ROUND_STATUS,
    add_practice,
    delete_answer,
    delete_interview,
    delete_round,
    draft_answers,
    get_interview,
    list_answers,
    list_interviews,
    list_rounds,
    rename_category,
    save_answer,
    save_interview,
    save_round,
    search,
    suggest_questions,
)
from life200.services.life_store import load_profile
from life200.services.tailor import TailorError
from life200.ui.common import (
    ai_models,
    ai_off_reason,
    ai_writer,
    session,
    stop_page,
    user_id,
)

AUTO = "Automatic (fastest free model)"
SEARCH_FROM = 6  # fewer questions than this are quicker to read than to search
LIKELY = "Likely for this job"

st.title("Interview prep")
# Long questions wrap; buttons centre wrapped lines unless told otherwise.
st.html(
    """<style>
    [class*="st-key-t_"] button * { text-align: left; }
    [class*="st-key-menu_"] button div[aria-hidden="true"] { display: none; }
    .answer { white-space: pre-wrap; line-height: 1.65; max-width: 52rem; }
    </style>"""
)

settings = get_settings()
with session() as s:
    profile = load_profile(s, user_id())
models = ai_models()

# Widgets can only be changed before they are drawn, so changes wait here for the next run.
for _key, _value in st.session_state.pop("_next", {}).items():
    st.session_state[_key] = _value

if "_flash" in st.session_state:
    st.toast(st.session_state.pop("_flash"), icon=":material/check:")


@dataclass
class Item:
    question: str
    category: str
    answer: str = ""
    warnings: list[str] = field(default_factory=list)
    drafts: list[dict[str, Any]] = field(default_factory=list)
    answer_id: int | None = None
    round_id: int | None = None
    kind: str = PRACTICE

    def where(self) -> dict[str, Any]:
        return {"round_id": self.round_id, "kind": self.kind}


def _items(
    interview: InterviewRow | None, with_defaults: bool, round_id: int | None, kind: str
) -> list[Item]:
    with session() as s:
        saved = [
            Item(
                a.question,
                a.category or OTHER,
                a.answer,
                list(a.warnings),
                list(a.drafts),
                a.id,
                a.round_id,
                a.kind or PRACTICE,
            )
            for a in list_answers(s, user_id(), interview.id if interview else None)
            if a.round_id == round_id and (a.kind or PRACTICE) == kind
        ]
    have = {i.question for i in saved}
    if not with_defaults:
        return saved
    defaults = [Item(q, c) for q, c in DEFAULT_CATEGORY.items() if q not in have]
    # Built-in questions stay in their usual order, answered or not; the user's own come after.
    order = {q: n for n, q in enumerate(GENERAL_QUESTIONS)}
    return sorted(defaults + saved, key=lambda i: order.get(i.question, len(order)))


def _save(item: Item, interview: InterviewRow | None, **changes: Any) -> None:
    with session() as s, s.begin():
        save_answer(
            s,
            user_id(),
            interview.id if interview else None,
            item.question,
            changes.pop("answer", None),
            changes.pop("warnings", None),
            category=changes.pop("category", item.category),
            drafts=changes.pop("drafts", None),
            **item.where(),
        )


def _toggle(key: str, default: bool = False) -> bool:
    """A header that opens and closes, remembered across reruns."""
    return bool(st.session_state.get(key, default))


def _flash(message: str) -> None:
    """Show a short confirmation after the page reloads."""
    st.session_state["_flash"] = message


def _next_run(key: str, value: Any) -> None:
    """Set a widget on the next run, such as emptying a text box."""
    st.session_state.setdefault("_next", {})[key] = value


def _popover_key(name: str) -> str:
    return f"{name}_{st.session_state.get(f'uses_{name}', 0)}"


def _close_popover(name: str) -> None:
    """Close it by giving it a new key. Setting its state to closed is not enough: the browser
    remembers it as open and opens it again on a later run."""
    st.session_state[f"uses_{name}"] = st.session_state.get(f"uses_{name}", 0) + 1


def _height(text: str) -> int:
    """Tall enough to read the whole answer without scrolling inside the box."""
    lines = sum(max(1, len(line) // 150 + 1) for line in (text or " ").splitlines())
    return max(140, min(900, 26 * lines + 40))


def _editor(label: str, saved: str, key: str, placeholder: str = "") -> str:
    """A text box that keeps unsaved typing while the user looks at another version."""
    if key not in st.session_state:
        st.session_state[key] = st.session_state.get(f"unsaved_{key}", saved)
    text = st.text_area(
        label,
        height=_height(st.session_state[key]),
        key=key,
        label_visibility="collapsed",
        placeholder=placeholder,
    )
    st.session_state[f"unsaved_{key}"] = text
    return text


def _forget(key: str) -> None:
    """Drop what was typed in an `_editor`, so it shows the saved text again."""
    st.session_state.pop(key, None)
    st.session_state.pop(f"unsaved_{key}", None)


def _model() -> str | None:
    """The AI model picked under "Write with AI"; None lets the app choose."""
    picked = st.session_state.get("ai_model", AUTO)
    return picked if picked in models else None


def _pick_model(key: str) -> None:
    st.session_state["ai_model"] = st.session_state[key]


def _generate(item: Item, interview: InterviewRow | None, key: str, base: str) -> None:
    """New AI versions are added to the ones already there; nothing is replaced."""
    count = int(st.session_state.get(f"g_n_{key}", 1))
    length = str(st.session_state.get(f"g_len_{key}", "Medium"))
    wishes = str(st.session_state.get(f"g_ask_{key}", ""))
    found = ai_writer(_model(), quick=True)
    assert found is not None
    write, label = found
    with st.spinner(f"Writing {count} version(s) with {label}…"):
        try:
            drafts = draft_answers(
                write,
                profile.as_text(),
                item.question,
                interview,
                count,
                length=length,
                instructions=wishes,
                base=base,
            )
        except TailorError as exc:
            st.error(f"{exc}. Nothing was changed.")
            return
    with session() as s, s.begin():
        save_answer(
            s,
            user_id(),
            interview.id if interview else None,
            item.question,
            category=item.category,
            drafts=item.drafts + [d.as_json() for d in drafts],
            **item.where(),
        )
        if drafts and drafts[0].usage is not None:
            record(s, user_id(), "interview", drafts[0].usage)
    st.session_state[f"view_{key}"] = len(item.drafts) + 1  # open the first new version
    _close_popover(f"ai_pop_{key}")
    _flash(f"Added {len(drafts)} new version(s).")
    st.rerun()


def _warn(warnings: list[str], key: str) -> None:
    hide = f"hide_warn_{key}"
    if not warnings or st.session_state.get(hide):
        return
    c1, c2 = st.columns([12, 1], vertical_alignment="center")
    c1.warning(
        "Not in your profile, please check: " + "; ".join(warnings), icon=":material/fact_check:"
    )
    if c2.button("", key=f"x_{hide}", icon=":material/close:", help="Hide this note"):
        st.session_state[hide] = True
        st.rerun()


@st.dialog("Are you sure?")
def _confirm_delete(what: str, delete: Callable[..., None], *args: Any) -> None:
    """Ask before deleting. Pass values in `args`: a closure over a loop variable would see
    the last item by the time the user answers."""
    st.markdown(f"Delete {what}? This cannot be undone.")
    with st.container(horizontal=True):
        if st.button(
            "Yes, delete", key="confirm_delete", type="primary", on_click=delete, args=args
        ):
            st.rerun()
        if st.button("Cancel", key="cancel_delete"):
            st.rerun()


def _ask_delete(what: str, delete: Callable[..., None], *args: Any) -> None:
    """Ask from inside another dialog: only one can be open, so this one opens on the next run."""
    st.session_state["_ask"] = (what, delete, *args)


def _delete_version(item: Item, interview: InterviewRow | None, key: str, version: int) -> None:
    _save(item, interview, drafts=item.drafts[: version - 1] + item.drafts[version:])
    for j in range(version, len(item.drafts) + 1):
        _forget(f"ver_{key}_{j}")
    st.session_state[f"view_{key}"] = 0
    _flash("Version deleted.")


def _delete_question(answer_id: int, key: str, versions: int) -> None:
    with session() as s, s.begin():
        delete_answer(s, user_id(), answer_id)
    for name in ("open", "view", "edit"):
        st.session_state.pop(f"{name}_{key}", None)
    for box in [f"ans_{key}", *[f"ver_{key}_{i + 1}" for i in range(versions)]]:
        _forget(box)
    _flash("Question deleted.")


def _delete_interview(interview_id: int) -> None:
    with session() as s, s.begin():
        delete_interview(s, user_id(), interview_id)
    _flash("Interview deleted.")


def _delete_round(round_id: int) -> None:
    with session() as s, s.begin():
        delete_round(s, user_id(), round_id)
    _flash("Round deleted.")


def _menu(item: Item, key: str, interview: InterviewRow | None, categories: list[str]) -> None:
    """Less common actions, kept out of the way of the answer."""
    name = f"menu_{key}"
    with st.popover(
        "",
        icon=":material/more_horiz:",
        type="tertiary",
        help="Category, new version, delete",
        key=_popover_key(name),
        on_change="rerun",
    ):
        move = st.selectbox(
            "Category",
            categories,
            index=categories.index(item.category),
            key=f"cat_{key}_{item.category}",
            accept_new_options=True,
            filter_mode="contains",
            help="Type a name to make a new category.",
        )
        if move and move.strip() and move.strip() != item.category:
            _save(item, interview, category=move)
            _close_popover(name)
            _flash(f"Moved to {move.strip()}.")
            st.rerun()
        if st.button("Add another version", key=f"blank_{key}", icon=":material/add:"):
            _save(item, interview, drafts=[*item.drafts, {"text": "", "warnings": [], "model": ""}])
            st.session_state[f"view_{key}"] = len(item.drafts) + 1
            _close_popover(name)
            st.rerun()
        if item.answer_id is not None and st.button(
            "Delete question", key=f"del_{key}", icon=":material/delete:"
        ):
            _close_popover(name)
            _confirm_delete(
                "this question and all its versions",
                _delete_question,
                item.answer_id,
                key,
                len(item.drafts),
            )


def _write_with_ai(item: Item, interview: InterviewRow | None, key: str, text: str) -> None:
    with st.popover(
        "Write with AI",
        icon=":material/auto_awesome:",
        disabled=not models,
        help=None if models else ai_off_reason(),
        key=_popover_key(f"ai_pop_{key}"),
        on_change="rerun",
    ):
        st.radio("Length", list(LENGTHS), index=1, horizontal=True, key=f"g_len_{key}")
        st.text_area(
            "Your instructions (optional)",
            key=f"g_ask_{key}",
            height=90,
            placeholder="e.g. sound more confident · mention my SQL work · simpler words",
        )
        rewrite = bool(text.strip()) and st.toggle(
            "Improve the answer I'm looking at",
            key=f"g_base_{key}",
            help="Off: write fresh from your profile.",
        )
        st.number_input("How many versions", 1, 3, 1, key=f"g_n_{key}")
        # One choice for the whole page, shown in every card.
        model_key = f"g_model_{key}"
        st.session_state[model_key] = _model() or AUTO
        st.selectbox(
            "AI model", [AUTO, *models], key=model_key, on_change=_pick_model, args=(model_key,)
        )
        if st.button("Generate", key=f"gen_{key}", type="primary"):
            _generate(item, interview, key, text if rewrite else "")


def _top_answer(item: Item, interview: InterviewRow | None, key: str, label: str) -> None:
    """Just the answer and Edit. The tools appear while editing, or when there is no answer."""
    edit_key, box = f"edit_{key}", f"ans_{key}"
    written = bool(item.answer.strip())
    if written and not _toggle(edit_key):
        st.html(f'<div class="answer">{escape(item.answer)}</div>')
        if st.button("Edit", key=f"edit_btn_{key}", icon=":material/edit:"):
            st.session_state[edit_key] = True
            st.rerun()
        return
    _warn(item.warnings, key)
    text = _editor(label, item.answer, box, "Write your answer, or let AI write a first version.")
    with st.container(horizontal=True):
        if st.button("Save", key=f"save_{key}_0", type="primary"):
            _save(item, interview, answer=text)
            _forget(box)
            st.session_state[edit_key] = False
            _flash("Saved.")
            st.rerun()
        _write_with_ai(item, interview, key, text)
        if written and st.button("Cancel", key=f"cancel_{key}", type="tertiary"):
            _forget(box)
            st.session_state[edit_key] = False
            st.rerun()


def _version(
    item: Item, interview: InterviewRow | None, key: str, current: int, seg_key: str, label: str
) -> None:
    draft = item.drafts[current - 1]
    box = f"ver_{key}_{current}"
    _warn(list(draft.get("warnings", [])), f"{key}_{current}")
    text = _editor("Version", draft.get("text", ""), box)
    with st.container(horizontal=True, vertical_alignment="center"):
        if st.button("Save", key=f"save_{key}_{current}", type="primary"):
            drafts = [dict(x) for x in item.drafts]
            drafts[current - 1]["text"] = text
            _save(item, interview, drafts=drafts)
            _flash("Saved.")
            st.rerun()
        if st.button(
            f"Use as {label[0].lower()}{label[1:]}",
            key=f"use_{key}_{current}",
            disabled=not text.strip(),
        ):
            _save(item, interview, answer=text, warnings=list(draft.get("warnings", [])))
            _forget(f"ans_{key}")
            st.session_state[f"edit_{key}"] = False
            _next_run(seg_key, 0)
            _flash(f"Saved as {label[0].lower()}{label[1:]}.")
            st.rerun()
        _write_with_ai(item, interview, key, text)
        st.space("stretch")
        st.caption(f"Written by {draft.get('model') or 'you'}", width="content")
        if st.button(
            "",
            key=f"vd_{key}_{current}",
            type="tertiary",
            icon=":material/delete:",
            help="Delete this version",
        ):
            _confirm_delete(f"version {current}", _delete_version, item, interview, key, current)


def _card(item: Item, key: str, interview: InterviewRow | None, categories: list[str]) -> None:
    open_key = f"open_{key}"
    is_open = _toggle(open_key)
    n = len(item.drafts)
    with st.container(border=True):
        head, menu = st.columns([14, 1], vertical_alignment="center")
        ready = bool(item.answer.strip())
        icon = ":material/check_circle:" if ready else ":material/radio_button_unchecked:"
        extra = f"  ·  :gray[{n} version{'s' if n != 1 else ''}]" if n and not is_open else ""
        if head.button(
            f"**{item.question}**{extra}",
            key=f"t_{key}",
            type="tertiary",
            icon=icon,
            wrap=True,
        ):
            st.session_state[open_key] = not is_open
            st.rerun()
        if not is_open:
            return
        with menu, st.container(horizontal=True, horizontal_alignment="right"):
            _menu(item, key, interview, categories)

        label = "What I answered" if item.kind == REAL else "Top answer"
        current = min(int(st.session_state.get(f"view_{key}", 0)), n)
        seg_key = f"seg_{key}_{n}"
        if n:
            names = [label, *[f"Version {i + 1}" for i in range(n)]]
            if seg_key not in st.session_state:
                st.session_state[seg_key] = current
            current = int(
                st.segmented_control(
                    "Answers",
                    range(n + 1),
                    format_func=lambda i: names[i],
                    key=seg_key,
                    label_visibility="collapsed",
                    required=True,
                )
                or 0
            )
        st.session_state[f"view_{key}"] = current
        if current == 0:
            _top_answer(item, interview, key, label)
        else:
            _version(item, interview, key, current, seg_key, label)


def _add_question(
    box: str, prefix: str, interview_id: int | None, round_id: int | None, kind: str, have: set[str]
) -> None:
    """Runs as soon as a question is picked or typed, then empties the box for the next one."""
    question = str(st.session_state.get(box) or "").strip()
    picked = str(st.session_state.get(f"nc_{prefix}") or "").strip() or OTHER
    # Left on Other, a common question keeps its usual category.
    category = None if picked == OTHER else picked
    st.session_state[box] = None
    if not question:
        return
    if question.casefold() in have:
        _flash("That question is already in the list.")
        return
    with session() as s, s.begin():
        if interview_id is not None and kind == PRACTICE:
            add_practice(s, user_id(), interview_id, round_id, [question])
        saved = save_answer(
            s, user_id(), interview_id, question, category=category, round_id=round_id, kind=kind
        )
        added_to = saved.category
    for key in [k for k in st.session_state if str(k).startswith(f"cat_open_{prefix}_")]:
        st.session_state[key] = True  # so the new question is in view
    _flash(f"Added to {added_to}.")


def _add_box(
    items: list[Item],
    categories: list[str],
    prefix: str,
    interview: InterviewRow | None,
    round_id: int | None,
    kind: str,
) -> None:
    """A category, then one box to pick a common question or type a new one. The category comes
    first because the question is added as soon as it is entered."""
    st.selectbox(
        "Category (or type a new one)",
        categories,
        index=categories.index(OTHER),
        key=f"nc_{prefix}",
        placeholder="Category",
        icon=":material/label:",
        accept_new_options=True,
        filter_mode="contains",
        width=230,
    )
    have = {i.question.casefold() for i in items}
    options: list[str] = []
    hint = "Type it and press Enter"
    if interview is not None:
        with session() as s:
            own = [a.question for a in list_answers(s, user_id(), None)]
        options = [q for q in dict.fromkeys([*GENERAL_QUESTIONS, *own]) if q.casefold() not in have]
        hint = "Pick a common one, or type your own and press Enter"
        if kind == REAL:
            hint = "What did they ask? Pick a common one, or type it and press Enter"
    box = f"nq_{prefix}"
    st.selectbox(
        "Add a question",
        options,
        index=None,
        key=box,
        placeholder=hint,
        icon=":material/add:",
        accept_new_options=True,
        filter_mode="contains",
        on_change=_add_question,
        args=(box, prefix, interview.id if interview else None, round_id, kind, have),
    )


def _list_tools(prefix: str, categories: list[str], rename: bool) -> str:
    """Search and list controls, right above the questions. Returns the search text."""
    with st.container(horizontal=True, vertical_alignment="center"):
        typed = st.text_input(
            "Search questions",
            key=f"search_{prefix}",
            type="search",
            placeholder="Search questions and answers",
            label_visibility="collapsed",
            icon=":material/search:",
            live=True,
            width=360,
        )
        query = (typed or "").strip()
        st.space("stretch")
        if rename:
            with st.popover(
                "Rename category",
                type="tertiary",
                key=_popover_key(f"rename_pop_{prefix}"),
                on_change="rerun",
            ):
                old = st.selectbox(
                    "Category", [c for c in categories if c != OTHER] or [OTHER], key=f"ro_{prefix}"
                )
                new = st.text_input("New name", key=f"rn_{prefix}")
                if st.button("Rename", key=f"rb_{prefix}", disabled=not new.strip()):
                    with session() as s, s.begin():
                        rename_category(s, user_id(), old, new)
                    _close_popover(f"rename_pop_{prefix}")
                    _next_run(f"rn_{prefix}", "")
                    _flash("Category renamed.")
                    st.rerun()
        if not query:
            keys = [f"cat_open_{prefix}_{c}" for c in categories]
            any_open = any(_toggle(k, True) for k in keys)
            if st.button(
                "Collapse all" if any_open else "Expand all",
                key=f"all_{prefix}",
                type="tertiary",
                icon=":material/unfold_less:" if any_open else ":material/unfold_more:",
            ):
                for k in keys:
                    st.session_state[k] = not any_open
                st.rerun()
    return query


def _questions(
    interview: InterviewRow | None,
    with_defaults: bool,
    round_id: int | None = None,
    kind: str = PRACTICE,
) -> None:
    items = _items(interview, with_defaults, round_id, kind)
    used = {i.category for i in items}
    categories = [*DEFAULT_QUESTIONS, *sorted(used - set(DEFAULT_QUESTIONS) - {OTHER}), OTHER]
    prefix = f"i{interview.id}r{round_id}{kind}" if interview else "g"
    with st.container(horizontal=True, vertical_alignment="bottom"):
        _add_box(items, categories, prefix, interview, round_id, kind)
        suggest = (
            interview is not None
            and kind == PRACTICE
            and st.button(
                "Suggest from job description",
                key=f"suggest_{round_id}",
                disabled=not models,
                help=None if models else ai_off_reason(),
                icon=":material/lightbulb:",
            )
        )
    if interview is not None and round_id is not None and kind == PRACTICE:
        _suggest_flow(interview, round_id, suggest, sum(i.category == LIKELY for i in items))
    if not items:
        st.caption(
            "After the interview, note what they asked and how you answered."
            if kind == REAL
            else "No questions yet."
        )
        return

    shown_categories = [c for c in categories if c in used]
    query = ""
    if len(items) >= SEARCH_FROM:
        query = _list_tools(prefix, shown_categories, rename=with_defaults)
    if query:
        items = [i for i in items if search([f"{i.question} {i.category} {i.answer}"], query)]
        if not items:
            st.caption("No questions match.")
    for cat in shown_categories:
        in_cat = [i for i in items if i.category == cat]
        if not in_cat:
            continue
        answered = sum(bool(i.answer.strip()) for i in in_cat)
        colour = "green" if answered == len(in_cat) else "gray"
        title = f"**{cat}** &nbsp; :{colour}-badge[{answered}/{len(in_cat)} ready]"
        cat_key = f"cat_open_{prefix}_{cat}"
        is_open = bool(query) or _toggle(cat_key, True)
        if query:
            st.markdown(title)
        elif st.button(
            title,
            key=f"h_{cat_key}",
            type="tertiary",
            icon=":material/expand_more:" if is_open else ":material/chevron_right:",
        ):
            st.session_state[cat_key] = not is_open
            st.rerun()
        if is_open:
            for item in in_cat:
                # Built-in questions keep one key, so saving the first answer leaves them open.
                built_in = interview is None and item.question in GENERAL_QUESTIONS
                ident = f"d{GENERAL_QUESTIONS.index(item.question)}" if built_in else item.answer_id
                _card(item, f"{prefix}_{ident}", interview, categories)


def _suggest(row: InterviewRow, round_id: int) -> None:
    found_writer = ai_writer(_model(), quick=True)
    assert found_writer is not None
    write, wlabel = found_writer
    with st.spinner(f"Reading the job description with {wlabel}…"):
        try:
            found, usage = suggest_questions(write, row)
        except TailorError as exc:
            st.error(str(exc))
            return
    with session() as s, s.begin():
        for q in found:
            save_answer(s, user_id(), row.id, q, category=LIKELY, round_id=round_id)
        if usage is not None:
            record(s, user_id(), "interview", usage)
    st.session_state[f"cat_open_i{row.id}r{round_id}{PRACTICE}_{LIKELY}"] = True
    st.rerun()


def _suggest_flow(row: InterviewRow, round_id: int, pressed: bool, likely: int) -> None:
    """Suggest questions, asking first when this round already has suggestions."""
    confirm = f"confirm_suggest_{round_id}"
    if pressed and not row.job_description.strip():
        st.toast("Paste the job description first.", icon=":material/description:")
        _interview_dialog(row)
    elif pressed and likely:
        st.session_state[confirm] = True
    elif pressed:
        _suggest(row, round_id)
    if not st.session_state.get(confirm):
        return
    with st.container(horizontal=True, vertical_alignment="center"):
        st.markdown(f"You already have {likely} suggested questions. Add more?", width="content")
        yes = st.button("Suggest more", key=f"yes_{round_id}", type="primary")
        if st.button("Cancel", key=f"no_{round_id}"):
            st.session_state.pop(confirm)
            st.rerun()
    if yes:
        st.session_state.pop(confirm)
        _suggest(row, round_id)


def _save_interview(interview_id: int) -> None:
    names = ("company", "role", "job_description", "notes", "applied_on")
    with session() as s, s.begin():
        save_interview(
            s,
            user_id(),
            interview_id,
            **{n: st.session_state[f"d_{n}_{interview_id}"] for n in names},
        )
    _flash("Saved.")


@st.dialog("Job and notes", width="large")
def _interview_dialog(row: InterviewRow) -> None:
    with st.form(f"details_{row.id}", border=False):
        c1, c2 = st.columns(2)
        c1.text_input("Company", row.company, key=f"d_company_{row.id}")
        c2.text_input("Role", row.role, key=f"d_role_{row.id}")
        st.date_input(
            "Applied on", row.applied_on, key=f"d_applied_on_{row.id}", format="DD/MM/YYYY"
        )
        st.text_area(
            "Job description", row.job_description, height=320, key=f"d_job_description_{row.id}"
        )
        st.text_area(
            "Notes",
            row.notes,
            height=100,
            placeholder="Interviewers, format, what you researched",
            key=f"d_notes_{row.id}",
        )
        if st.form_submit_button(
            "Save",
            key=f"save_interview_{row.id}",
            type="primary",
            on_click=_save_interview,
            args=(row.id,),
        ):
            st.rerun()


def _save_round(interview_id: int, round_id: int) -> None:
    names = ("name", "on", "at", "status", "notes")
    with session() as s, s.begin():
        save_round(
            s,
            user_id(),
            interview_id,
            round_id,
            **{n: st.session_state[f"r_{n}_{round_id}"] for n in names},
        )
    _flash("Saved.")


@st.dialog("Round details", width="medium")
def _round_dialog(r: InterviewRoundRow) -> None:
    with st.form(f"round_{r.id}", border=False):
        c1, c2 = st.columns(2)
        c1.text_input("Name", r.name, key=f"r_name_{r.id}")
        c2.selectbox(
            "Status",
            list(ROUND_STATUS),
            index=list(ROUND_STATUS).index(r.status) if r.status in ROUND_STATUS else 0,
            format_func=ROUND_STATUS.__getitem__,
            key=f"r_status_{r.id}",
        )
        c1.date_input("Date", value=r.on, key=f"r_on_{r.id}")
        c2.time_input("Time", value=r.at, step=900, key=f"r_at_{r.id}")
        st.text_area(
            "How it went",
            r.notes,
            height=120,
            placeholder="Who you met, what to improve",
            key=f"r_notes_{r.id}",
        )
        if st.form_submit_button(
            "Save",
            key=f"save_round_{r.id}",
            type="primary",
            on_click=_save_round,
            args=(r.interview_id, r.id),
        ):
            st.rerun()
    if st.button(
        "Delete round",
        key=f"del_round_{r.id}",
        type="tertiary",
        icon=":material/delete:",
        on_click=_ask_delete,
        args=(f"the round **{r.name or 'Round'}** and its questions", _delete_round, r.id),
    ):
        st.rerun()


def _applied_day(apps: pd.DataFrame, job_id: object) -> date | None:
    """The day the user applied to this job in Life200, if they did."""
    if job_id is None:
        return None
    applied = apps.loc[apps["Job id"] == job_id, "Applied"]
    return None if applied.empty or pd.isna(applied.iloc[0]) else applied.iloc[0].date()


def _round_name_box(label: str, key: str, default: int = 0) -> str:
    """Pick a usual round name, or type your own."""
    picked = st.selectbox(
        f"{label} (or type your own)",
        ROUND_NAMES,
        index=default,
        key=key,
        accept_new_options=True,
        filter_mode="contains",
    )
    return str(picked or "").strip() or "Round"


if "_ask" in st.session_state:
    _confirm_delete(*st.session_state.pop("_ask"))

# The Schedule page sets this to open one interview here.
general, company = st.tabs(
    ["Common questions", "My interviews"], default=st.session_state.get("interview_tab")
)

with general:
    _questions(None, with_defaults=True)

with company:
    with session() as s:
        interviews = [(i.id, i.company, i.role) for i in list_interviews(s, user_id())]
    names = {i[0]: " · ".join(x for x in i[1:] if x) or "(untitled)" for i in interviews}
    if "new_interview" in st.session_state:
        st.session_state["pick_interview"] = st.session_state.pop("new_interview")
    top = st.container(horizontal=True, vertical_alignment="center")
    chosen = top.selectbox(
        "Interview",
        [None, *names],
        index=1 if interviews else 0,
        format_func=lambda i: "+ New interview" if i is None else names[i],
        key="pick_interview",
        label_visibility="collapsed",
    )

    if chosen is None:
        with session() as s:
            apps = list_applications(s, user_id())
        pick = st.selectbox(
            "Fill in from one of my applications (optional)",
            [None, *apps["Job id"].tolist()],
            format_func=lambda j: (
                "Type it in myself"
                if j is None
                else " — ".join(
                    str(x) for x in apps.loc[apps["Job id"] == j, ["Title", "Company"]].iloc[0]
                )
            ),
        )
        job = None
        if pick is not None:
            with session() as s:
                job = s.get(JobPostingRow, int(pick))
                if job is not None:
                    s.expunge(job)
        with st.form(f"new_interview_{pick}"):
            c1, c2 = st.columns(2)
            company_name = c1.text_input("Company *", job.company or "" if job else "")
            role = c2.text_input("Role *", job.title if job else "")
            c1, c2 = st.columns(2)
            with c1:
                first_round = _round_name_box("First round", "first_round")
            applied_on = c2.date_input(
                "Applied on (optional, shows on Schedule)",
                _applied_day(apps, pick),
                format="DD/MM/YYYY",
            )
            with st.expander("Job description (optional, makes answers fit the role)"):
                jd = st.text_area(
                    "Job description",
                    job.description if job else "",
                    height=450,
                    label_visibility="collapsed",
                )
            if st.form_submit_button("Create interview", type="primary"):
                if not company_name.strip() or not role.strip():
                    st.error("Add the company and the role.")
                else:
                    with session() as s, s.begin():
                        new = save_interview(
                            s,
                            user_id(),
                            None,
                            company=company_name.strip(),
                            role=role.strip(),
                            job_description=jd,
                            applied_on=applied_on,
                        )
                        save_round(s, user_id(), new.id, name=first_round)
                        st.session_state["new_interview"] = new.id
                    st.rerun()
        stop_page()

    with session() as s:
        row = get_interview(s, user_id(), chosen)
        assert row is not None
        s.expunge(row)
        rounds = list_rounds(s, user_id(), row.id)
        for r in rounds:
            s.expunge(r)

    if top.button("Job and notes", key=f"details_btn_{row.id}", icon=":material/description:"):
        _interview_dialog(row)
    if top.button(
        "",
        key=f"del_interview_{row.id}",
        icon=":material/delete:",
        help="Delete this interview",
    ):
        _confirm_delete(
            f"the interview **{names[row.id]}**, its rounds and questions",
            _delete_interview,
            row.id,
        )

    def _when(r: InterviewRoundRow) -> str:
        if r.on is None:
            return ""
        return r.on.strftime("%a %d %b") + (r.at.strftime(" %H:%M") if r.at else "")

    labels = [
        f"{ROUND_STATUS.get(r.status, '')[:2]} {n + 1}. {r.name or 'Round'}"
        + (f" · {_when(r)}" if _when(r) else "")
        for n, r in enumerate(rounds)
    ]
    tabs = st.tabs([*labels, "+ Add a round"])

    with tabs[-1], st.form("add_round", clear_on_submit=True):
        c1, c2, c3 = st.columns([2, 1, 1])
        with c1:
            name = _round_name_box("Round", f"new_round_{row.id}", default=1)
        day = c2.date_input("Date (optional)", value=None)
        at = c3.time_input("Time (optional)", value=None, step=900)
        if st.form_submit_button("Add round", type="primary"):
            with session() as s, s.begin():
                save_round(s, user_id(), row.id, name=name, on=day, at=at)
            st.rerun()

    for tab, r in zip(tabs, rounds, strict=False):
        with tab:
            with st.container(horizontal=True, vertical_alignment="center"):
                kind = st.segmented_control(
                    "Questions",
                    [PRACTICE, REAL],
                    default=PRACTICE,
                    format_func={PRACTICE: "Practice", REAL: "Real questions asked"}.__getitem__,
                    key=f"kind_{r.id}",
                    label_visibility="collapsed",
                    required=True,
                )
                st.space("stretch")
                if st.button(
                    "Round details",
                    key=f"round_btn_{r.id}",
                    type="tertiary",
                    icon=":material/edit_calendar:",
                ):
                    _round_dialog(r)
            _questions(row, with_defaults=False, round_id=r.id, kind=kind or PRACTICE)
