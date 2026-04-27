import datetime
import uuid

import pytest

from beaverhabits.app.auth import user_create, user_deletion
from beaverhabits.app.crud import (
    backfill_completion_history,
    get_async_session_context,
    get_global_history_page,
    get_habit_history_page,
    get_user_image,
    get_user_habit_list,
    rebuild_completion_history,
    rebuild_user_completion_history,
    save_user_image,
    update_user_habit_list,
)
from beaverhabits.app.db import HabitListModel, create_db_and_tables, engine
from beaverhabits.views import dummy_habit_list


def _build_days(count: int) -> list[datetime.date]:
    today = datetime.date(2026, 4, 25)
    return [today - datetime.timedelta(days=index) for index in reversed(range(count))]


def _set_record_completion_times(data: dict) -> dict:
    habits = data["habits"]
    target_habit = habits[0]
    target_habit["records"] = [
        {
            "day": "2026-04-20",
            "done": True,
            "completed_at": "2026-04-20T08:00:00+00:00",
            "text": "first",
        },
        {
            "day": "2026-04-21",
            "done": True,
            "completed_at": "2026-04-21T09:00:00+00:00",
            "text": "second",
        },
        {
            "day": "2026-04-22",
            "done": True,
            "completed_at": "2026-04-22T10:00:00+00:00",
            "text": "third",
        },
    ]

    other_habit = habits[1]
    other_habit["records"] = [
        {
            "day": "2026-04-23",
            "done": True,
            "completed_at": "2026-04-23T11:00:00+00:00",
            "text": "other",
        }
    ]

    for habit in habits[2:]:
        habit["records"] = []

    return data


@pytest.fixture
async def history_user():
    await create_db_and_tables()

    email = f"history_{uuid.uuid4()}@test.com"
    user = await user_create(email=email, password="test")
    try:
        yield user
    finally:
        await user_deletion(user)
        await engine.dispose()


async def test_database_history_queries_are_paginated(history_user):
    data = _set_record_completion_times(dummy_habit_list(_build_days(5)).data)
    await update_user_habit_list(history_user, data)

    habit_rows, habit_total = await get_habit_history_page(
        history_user,
        str(data["habits"][0]["id"]),
        page=1,
        page_size=2,
    )
    assert habit_total == 3
    assert len(habit_rows) == 2
    assert [row.text for row in habit_rows] == ["third", "second"]

    next_rows, next_total = await get_habit_history_page(
        history_user,
        str(data["habits"][0]["id"]),
        page=2,
        page_size=2,
    )
    assert next_total == 3
    assert len(next_rows) == 1
    assert next_rows[0].text == "first"

    global_rows, global_total = await get_global_history_page(
        history_user,
        page=1,
        page_size=3,
    )
    assert global_total == 4
    assert len(global_rows) == 3
    assert [row.text for row in global_rows] == ["other", "third", "second"]


async def test_database_history_pagination_bounds_are_normalized(history_user):
    data = _set_record_completion_times(dummy_habit_list(_build_days(5)).data)
    await update_user_habit_list(history_user, data)

    rows, total = await get_global_history_page(history_user, page=0, page_size=0)

    assert total == 4
    assert len(rows) == 1
    assert rows[0].text == "other"


async def test_backfill_completion_history_for_existing_habit_lists(history_user):
    data = _set_record_completion_times(dummy_habit_list(_build_days(5)).data)
    async with get_async_session_context() as session:
        session.add(HabitListModel(user_id=history_user.id, data=data))
        await session.commit()

    backfilled_count = await backfill_completion_history()
    assert backfilled_count >= 1

    global_rows, global_total = await get_global_history_page(
        history_user,
        page=1,
        page_size=10,
    )
    assert global_total == 4
    assert len(global_rows) == 4


async def test_rebuild_completion_history_replaces_existing_rows(history_user):
    initial_data = _set_record_completion_times(dummy_habit_list(_build_days(5)).data)
    await update_user_habit_list(history_user, initial_data)

    habit_list = await get_user_habit_list(history_user)
    updated_data = habit_list.data.copy()
    updated_habits = [habit.copy() for habit in updated_data["habits"]]
    updated_data["habits"] = updated_habits
    updated_habits[0]["records"] = [
        {
            "day": "2026-04-24",
            "done": True,
            "completed_at": "2026-04-24T07:30:00+00:00",
            "text": "replacement",
        }
    ]
    updated_habits[1]["records"] = []

    async with get_async_session_context() as session:
        await rebuild_completion_history(session, history_user, updated_data)
        await session.commit()

    global_rows, global_total = await get_global_history_page(
        history_user,
        page=1,
        page_size=10,
    )
    assert global_total == 1
    assert [row.text for row in global_rows] == ["replacement"]


async def test_backfill_skips_users_with_existing_history(history_user):
    data = _set_record_completion_times(dummy_habit_list(_build_days(5)).data)
    await update_user_habit_list(history_user, data)

    backfilled_count = await backfill_completion_history()
    assert backfilled_count == 0


async def test_rebuild_user_completion_history_uses_latest_habit_list(history_user):
    initial_data = _set_record_completion_times(dummy_habit_list(_build_days(5)).data)
    await update_user_habit_list(history_user, initial_data)

    replacement_data = initial_data.copy()
    replacement_habits = [habit.copy() for habit in replacement_data["habits"]]
    replacement_data["habits"] = replacement_habits
    replacement_habits[0]["records"] = [
        {
            "day": "2026-04-25",
            "done": True,
            "completed_at": "2026-04-25T06:45:00+00:00",
            "text": "manual rebuild",
        }
    ]
    for habit in replacement_habits[1:]:
        habit["records"] = []

    await update_user_habit_list(history_user, replacement_data)

    row_count = await rebuild_user_completion_history(history_user)
    assert row_count == 1

    global_rows, global_total = await get_global_history_page(
        history_user,
        page=1,
        page_size=10,
    )
    assert global_total == 1
    assert [row.text for row in global_rows] == ["manual rebuild"]


async def test_get_user_image_returns_saved_image(history_user):
    saved_image = await save_user_image(history_user, b"image-bytes")

    image = await get_user_image(saved_image.unique_id, history_user)

    assert image is not None
    assert image.unique_id == saved_image.unique_id
    assert image.blob == b"image-bytes"
