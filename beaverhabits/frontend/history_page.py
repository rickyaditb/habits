import datetime
from dataclasses import dataclass
from urllib.parse import urlencode

import pytz
from nicegui import context, ui

from beaverhabits.app import crud
from beaverhabits.app.db import User
from beaverhabits.frontend.layout import layout
from beaverhabits.storage.meta import (
    get_habit_history_path,
    get_habit_page_path,
    get_root_path,
)
from beaverhabits.storage.storage import Habit, HabitList, PageResult
from beaverhabits.utils import get_or_create_user_timezone_sync

HISTORY_CONTENT_WIDTH = 420
HISTORY_PAGE_SIZE = 50


@dataclass
class HistoryRecordView:
    day: datetime.date
    completed_at: datetime.datetime | None
    text: str


def _format_completed_at(value: datetime.datetime | None) -> str:
    if value is None:
        return "Time unavailable"

    timezone_name = get_or_create_user_timezone_sync()
    timezone = pytz.timezone(timezone_name)
    if value.tzinfo is None:
        value = pytz.UTC.localize(value)

    local_value = value.astimezone(timezone)
    today = datetime.datetime.now(timezone).date()
    if local_value.date() == today:
        return local_value.strftime("%I:%M %p").lstrip("0")

    return local_value.strftime("%d %b %Y")


def _history_row(habit: Habit, record) -> None:
    with ui.row().classes("w-full items-start justify-between px-4 py-3 gap-4"):
        with ui.column().classes("gap-0"):
            ui.link(habit.name, get_habit_page_path(habit)).classes(
                "text-base no-underline hover:no-underline"
            )
            ui.label(record.day.strftime("%A, %d %b %Y")).classes("text-sm text-gray-500")
            if record.text:
                ui.label(record.text).classes("text-sm text-gray-500 whitespace-pre-wrap")

        with ui.column().classes("gap-0 items-end shrink-0"):
            ui.badge("Checked").props("color=positive")
            ui.label(_format_completed_at(record.completed_at)).classes("text-sm text-gray-500")


async def _database_habit_history_page(
    user: User, habit: Habit, page: int
) -> PageResult[tuple[Habit, HistoryRecordView]]:
    rows, total_count = await crud.get_habit_history_page(
        user, str(habit.id), page, HISTORY_PAGE_SIZE
    )
    return PageResult(
        items=[
            (
                habit,
                HistoryRecordView(
                    day=row.day.date(),
                    completed_at=row.completed_at,
                    text=row.text or "",
                ),
            )
            for row in rows
        ],
        total_count=total_count,
        page=page,
        page_size=HISTORY_PAGE_SIZE,
    )


async def _database_global_history_page(
    user: User, habit_list: HabitList, page: int
) -> PageResult[tuple[Habit, HistoryRecordView]]:
    rows, total_count = await crud.get_global_history_page(user, page, HISTORY_PAGE_SIZE)
    habits_by_id = {str(habit.id): habit for habit in habit_list.habits}
    return PageResult(
        items=[
            (
                habits_by_id[row.habit_id],
                HistoryRecordView(
                    day=row.day.date(),
                    completed_at=row.completed_at,
                    text=row.text or "",
                ),
            )
            for row in rows
            if row.habit_id in habits_by_id
        ],
        total_count=total_count,
        page=page,
        page_size=HISTORY_PAGE_SIZE,
    )


def _page_url(base_path: str, page: int) -> str:
    if page <= 1:
        return base_path
    return f"{base_path}?{urlencode({'page': page})}"


def _current_page() -> int:
    query = context.client.request.query_params.get("page", "1")
    try:
        return max(1, int(query))
    except ValueError:
        return 1


def _render_history_page(
    page_result: PageResult[tuple[Habit, object]],
    base_path: str,
) -> None:
    current_page = page_result.page
    total_pages = page_result.total_pages

    total_records = page_result.total_count
    start_index = (page_result.page - 1) * page_result.page_size
    end_index = min(start_index + len(page_result.items), total_records)

    ui.label(f"Showing {start_index + 1}-{end_index} of {total_records}").classes(
        "text-sm text-gray-500"
    )

    with ui.card().classes("w-full no-shadow p-0 overflow-hidden"):
        for index, (habit, record) in enumerate(page_result.items):
            _history_row(habit, record)

            if index < len(page_result.items) - 1:
                ui.separator()

    if total_pages > 1:
        with ui.row().classes("w-full items-center justify-between gap-3"):
            previous_button = ui.button("Previous")
            previous_button.props("flat")
            previous_button.set_enabled(current_page > 1)
            if current_page > 1:
                previous_button.on_click(
                    lambda: ui.navigate.to(_page_url(base_path, current_page - 1))
                )

            ui.label(f"Page {current_page} of {total_pages}").classes(
                "text-sm text-gray-500"
            )

            next_button = ui.button("Next")
            next_button.props("flat color=primary")
            next_button.set_enabled(current_page < total_pages)
            if current_page < total_pages:
                next_button.on_click(
                    lambda: ui.navigate.to(_page_url(base_path, current_page + 1))
                )


async def history_page_ui(habit: Habit, user: User | None = None):
    current_page = _current_page()
    with layout(
        title=f"{habit.name} History",
        habit=habit,
        content_width=HISTORY_CONTENT_WIDTH,
    ):
        with ui.column().classes("gap-3 w-full"):
            ui.label("Completion History").classes("text-xl font-medium")

            if user is None:
                page_result = habit.completed_records_page(current_page, HISTORY_PAGE_SIZE)
                if not page_result.items:
                    ui.label("No completed days yet.").classes("text-gray-500")
                    return

                _render_history_page(
                    PageResult(
                        items=[(habit, record) for record in page_result.items],
                        total_count=page_result.total_count,
                        page=page_result.page,
                        page_size=page_result.page_size,
                    ),
                    get_habit_history_path(habit),
                )
                return

            page_result = await _database_habit_history_page(user, habit, current_page)
            if not page_result.items:
                ui.label("No completed days yet.").classes("text-gray-500")
                return
            _render_history_page(page_result, get_habit_history_path(habit))


async def all_history_page_ui(habit_list: HabitList, user: User | None = None):
    current_page = _current_page()
    with layout(
        title="History",
        habit_list=habit_list,
        content_width=HISTORY_CONTENT_WIDTH,
    ):
        with ui.column().classes("gap-3 w-full"):
            ui.label("Completion History").classes("text-xl font-medium")

            if user is None:
                page_result = habit_list.global_completed_records_page(
                    current_page, HISTORY_PAGE_SIZE
                )
                if not page_result.items:
                    ui.label("No completed days yet.").classes("text-gray-500")
                    return

                _render_history_page(page_result, f"{get_root_path()}/history")
                return

            page_result = await _database_global_history_page(
                user, habit_list, current_page
            )
            if not page_result.items:
                ui.label("No completed days yet.").classes("text-gray-500")
                return
            _render_history_page(page_result, f"{get_root_path()}/history")