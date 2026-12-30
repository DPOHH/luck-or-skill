"""The Learn page, the first one people see: a course, a dictionary, and how to use this site.

It opens without fetching anything, so it works before any stock has loaded.
"""

from __future__ import annotations

from dataclasses import dataclass

import streamlit as st

from luck_or_skill.ui import guide
from luck_or_skill.ui.common import header
from luck_or_skill.ui.course import LESSONS, PARTS, Lesson
from luck_or_skill.ui.parts import card
from luck_or_skill.ui.words import GLOSSARY

DONE, AT = "lessons_done", "lesson_at"


@dataclass(frozen=True)
class Links:
    ticker: object = None
    whatif: object = None
    game: object = None
    report_card: object = None


def page(links: Links | None = None) -> None:
    minutes = sum(lesson.minutes for lesson in LESSONS)
    header(
        "Learn how money works",
        f"{len(LESSONS)} short lessons, about {minutes} minutes in all. Start with your own money, "
        "then see how investing works, then learn to question any number you are shown, "
        "**including the ones on this site**. Nothing here tells you what to buy.",
        "school",
        "sand",
    )
    links = links or Links()
    _try_it(links)
    course, words, site = st.tabs(
        [":material/menu_book: Course", ":material/search: Dictionary",
         ":material/explore: Using this site"],
        key="beginner_tabs",
    )  # fmt: skip
    with course:
        _course()
    with words:
        _dictionary()
    with site:
        _site(links)


def _try_it(links: Links) -> None:
    doors = (
        (links.game, "Guess where a hidden chart went next", "sports_esports"),
        (links.whatif, "See what inflation did to markets", "science"),
        (links.report_card, "Check if this site's score works", "fact_check"),
    )
    with st.container(horizontal=True):
        for target, label, icon in doors:
            if target:
                st.page_link(target, label=label, icon=f":material/{icon}:")


def _course() -> None:
    done: set[int] = st.session_state.setdefault(DONE, set())
    at: int = st.session_state.setdefault(AT, 0)
    st.progress(len(done) / len(LESSONS), f"{len(done)} of {len(LESSONS)} lessons finished")
    if len(done) == len(LESSONS):
        st.success("You finished the course. The dictionary and this page stay here whenever you "
                   "need them.", icon=":material/celebration:")  # fmt: skip
    with st.expander("All lessons", icon=":material/list:", key="all_lessons", expanded=True):
        first = 0
        for part, count in PARTS:
            st.markdown(f"**{part}**")
            grid = st.grid(3, min_column_width=240, gap="xsmall")
            for i in range(first, first + count):
                icon = "check_circle" if i in done else LESSONS[i].icon
                grid.button(
                    f"{i + 1}. {LESSONS[i].title}",
                    icon=f":material/{icon}:",
                    key=f"lesson-{i}",
                    type="primary" if i == at else "tertiary",
                    on_click=_open,
                    args=(i,),
                )
            first += count
    with card("lesson"), st.container(width=860):
        _lesson(at, LESSONS[at], done)


def part_of(i: int) -> str:
    """The name of the part that a lesson belongs to."""
    for part, count in PARTS:
        if i < count:
            return part
        i -= count
    raise IndexError("There is no such lesson")


def _open(i: int) -> None:
    st.session_state[AT] = i


def _lesson(i: int, lesson: Lesson, done: set[int]) -> None:
    st.caption(f"{part_of(i)} · Lesson {i + 1} of {len(LESSONS)} · about {lesson.minutes} minutes")
    st.header(lesson.title, icon=f":material/{lesson.icon}:")
    # A bare $ would start a formula.
    st.markdown(lesson.body.replace("\\$", "$").replace("$", "\\$"))
    if lesson.demo:
        with st.container(key=f"tile-demo-{i}"):
            lesson.demo()
    st.markdown("**Remember**\n" + "\n".join(f"- {text}" for text in lesson.remember))
    with st.container(key=f"tile-quiz-{i}"):
        _quiz(i, lesson, done)
    if lesson.sources:
        st.caption("Read more: " + " · ".join(f"[{name}]({url})" for name, url in lesson.sources))
    with st.container(horizontal=True, horizontal_alignment="distribute"):
        st.button("Back", icon=":material/arrow_back:", disabled=i == 0, on_click=_open,
                  args=(i - 1,))  # fmt: skip
        if i + 1 < len(LESSONS):
            st.button("Next lesson", icon=":material/arrow_forward:", icon_position="right",
                      type="primary" if i in done else "secondary", on_click=_open,
                      args=(i + 1,))  # fmt: skip


def _quiz(i: int, lesson: Lesson, done: set[int]) -> None:
    options = [text.replace("$", "\\$") for text in lesson.options]
    picked = st.radio(
        f"**Quick question.** {lesson.question}".replace("$", "\\$"),
        range(len(options)),
        index=None,
        format_func=options.__getitem__,
        key=f"quiz-{i}",
        persist_state="session",
    )
    if picked is None:
        return
    why = lesson.why.replace("$", "\\$")
    if picked != lesson.answer:
        st.warning("Not quite. Have another look and try again.", icon=":material/refresh:")
        return
    st.success(f"That's right. {why}", icon=":material/check_circle:")
    if i not in done:
        done.add(i)
        st.rerun()  # so the list and the progress bar show it


def _dictionary() -> None:
    with card("dictionary"):
        wanted = st.text_input(
            "Find a word",
            type="search",
            placeholder="Such as P/E or inflation",
            icon=":material/search:",
            key="word",
            live=True,
        )
        found = {
            term: text
            for term, text in sorted(GLOSSARY.items(), key=lambda x: x[0].lower())
            if not wanted or wanted.lower() in f"{term} {text}".lower()
        }
        if not found:
            st.info("That word isn't here yet.")
        grid = st.grid(2, min_column_width=300, gap="small")
        for term, text in found.items():
            grid.markdown(f"**{term}:** {text}")


def _site(links: Links) -> None:
    with card("site"):
        guide.body()
        if links.ticker and links.whatif:
            with st.container(horizontal=True):
                st.page_link(links.ticker, label="Open a stock", icon=":material/arrow_forward:")
                st.page_link(
                    links.whatif, label="Try the What if page", icon=":material/arrow_forward:"
                )
