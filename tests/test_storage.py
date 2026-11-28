import asyncio
import datetime
import json
import uuid
from unittest.mock import patch

import pytest
import pytz
from nicegui import ui
from nicegui.testing import User

from beaverhabits import views
from beaverhabits.app import crud
from beaverhabits.app.auth import user_authenticate, user_create
from beaverhabits.app.db import User as HabitUser
from beaverhabits.app.db import create_db_and_tables, engine
from beaverhabits.configs import StorageType, settings
from beaverhabits.frontend.history_page import _format_completed_at
from beaverhabits.storage.dict import DictHabit, DictHabitList
from beaverhabits.storage.user_db import UserDatabaseStorage
from beaverhabits.storage.user_file import FilePersistentDict
from beaverhabits.utils import dummy_days


async def test_tick_stores_completed_at_timestamp():
    habit_list = DictHabitList(
        {
            "habits": [
                {
                    "id": "habit-1",
                    "name": "Running",
                    "records": [],
                }
            ]
        }
    )
    habit = DictHabit(habit_list.data["habits"][0], habit_list)

    day = datetime.date(2026, 4, 22)
    record = await habit.tick(day, True)

    assert record.completed_at is not None
    assert record.completed_at.tzinfo is not None
    assert record.completed_at.tzinfo.utcoffset(record.completed_at) == pytz.UTC.utcoffset(
        record.completed_at
    )

    previous_completed_at = record.completed_at
    record = await habit.tick(day, False)
    assert record.completed_at == previous_completed_at


async def test_tick_waits_for_durable_save_and_retries_unchanged_state():
    habit_list = DictHabitList(
        {"habits": [{"id": "habit-1", "name": "Running", "records": []}]}
    )
    attempts = 0

    async def persist(habit, day, done, text):
        nonlocal attempts
        attempts += 1
        record = habit._tick_in_memory(day, done, text)
        if attempts == 1:
            raise OSError("disk unavailable")
        return record

    habit_list.persist_completion = persist
    habit = habit_list.habits[0]
    day = datetime.date(2026, 4, 22)

    with pytest.raises(OSError, match="disk unavailable"):
        await habit.tick(day, True, "done")

    record = await habit.tick(day, True, "done")
    assert record.done
    assert record.text == "done"
    assert attempts == 2


async def test_file_persistent_dict_durable_save_writes_snapshot(tmp_path):
    path = tmp_path / "user.json"
    persistent = FilePersistentDict(
        path,
        encoding="utf-8",
    )
    dict.__setitem__(persistent, "data", {"habits": [{"records": [{"done": True}]}]})

    await persistent.persist()

    assert json.loads(path.read_text(encoding="utf-8")) == dict(persistent)


async def test_file_persistent_dict_durable_save_propagates_and_retries(tmp_path):
    path = tmp_path / "user.json"
    persistent = FilePersistentDict(path, encoding="utf-8")
    dict.__setitem__(persistent, "data", {"records": [{"done": True}]})
    write_content = persistent._write_content
    attempts = 0

    async def fail_once(content):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise OSError("disk full")
        await write_content(content)

    persistent._write_content = fail_once
    with pytest.raises(OSError, match="disk full"):
        await persistent.persist()

    await persistent.persist()
    assert json.loads(path.read_text(encoding="utf-8")) == dict(persistent)
    assert attempts == 2


async def test_database_completion_save_propagates_and_retries(habit_user, monkeypatch):
    storage = UserDatabaseStorage()
    await storage.init_user_habit_list(
        habit_user, DictHabitList({"habits": [{"id": "test", "name": "Run", "records": []}]})
    )
    habit = (await storage.get_user_habit_list(habit_user)).habits[0]
    day = datetime.date(2026, 4, 22)
    write = crud.update_user_habit_completion
    attempts = 0

    async def fail_once(*args):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise OSError("database unavailable")
        return await write(*args)

    monkeypatch.setattr(crud, "update_user_habit_completion", fail_once)

    with pytest.raises(OSError, match="database unavailable"):
        await habit.tick(day, True)

    await habit.tick(day, True)
    assert attempts == 2
    assert (await storage.get_user_habit_list(habit_user)).habits[0].record_by(day).done


async def test_database_ticks_from_separately_loaded_lists_preserve_both_ticks(habit_user):
    storage = UserDatabaseStorage()
    await storage.init_user_habit_list(
        habit_user, DictHabitList({"habits": [{"name": "Running", "records": []}]})
    )
    first = (await storage.get_user_habit_list(habit_user)).habits[0]
    second = (await storage.get_user_habit_list(habit_user)).habits[0]
    assert first.id == second.id
    first_day = datetime.date(2026, 4, 22)
    second_day = datetime.date(2026, 4, 23)

    completed, _ = await asyncio.gather(
        first.tick(first_day, True, "first"), second.tick(second_day, True, "second")
    )
    repeated = await second.tick(first_day, True)
    assert repeated.completed_at == completed.completed_at
    assert repeated.text == "first"

    fresh = (await storage.get_user_habit_list(habit_user)).habits[0]
    assert fresh.record_by(first_day).text == "first"
    assert fresh.record_by(second_day).text == "second"
    rows, total = await crud.get_habit_history_page(habit_user, first.id, 1, 10)
    assert total == 2
    assert {row.day.date() for row in rows} == {first_day, second_day}


async def test_history_is_sorted_by_check_time_not_habit_day():
    habit_list = DictHabitList(
        {
            "habits": [
                {
                    "id": "habit-1",
                    "name": "Running",
                    "records": [
                        {
                            "day": "2026-04-22",
                            "done": True,
                            "completed_at": "2026-04-22T08:00:00+00:00",
                        },
                        {
                            "day": "2026-04-18",
                            "done": True,
                            "completed_at": "2026-04-22T09:00:00+00:00",
                        },
                    ],
                }
            ]
        }
    )
    habit = DictHabit(habit_list.data["habits"][0], habit_list)

    records = habit.completed_records_page(page=1, page_size=50).items

    assert [record.day for record in records] == [
        datetime.date(2026, 4, 18),
        datetime.date(2026, 4, 22),
    ]


def test_format_completed_at_shows_time_only_for_today():
    timezone = pytz.timezone("UTC")
    fixed_now = timezone.localize(datetime.datetime(2026, 4, 22, 12, 0, 0))

    class FixedDateTime(datetime.datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed_now if tz is not None else fixed_now.replace(tzinfo=None)

    with patch("beaverhabits.frontend.history_page.datetime.datetime", FixedDateTime):
        today_value = timezone.localize(datetime.datetime(2026, 4, 22, 9, 15, 0))
        older_value = timezone.localize(datetime.datetime(2026, 4, 21, 9, 15, 0))

        assert _format_completed_at(today_value) == "9:15 AM"
        assert _format_completed_at(older_value) == "21 Apr 2026"
EMAIL = f"{uuid.uuid1()}@test.com"
PASSWORD = "test"


@pytest.fixture
async def habit_user():
    await create_db_and_tables()

    user = await user_authenticate(email=EMAIL, password=PASSWORD)
    if not user:
        user = await user_create(email=EMAIL, password=PASSWORD)
    yield user

    # close db connection after test
    await engine.dispose()


async def test_user_session(user: User):
    @ui.page("/")
    async def page():
        days = await dummy_days(5)
        habit_list = views.get_or_create_session_habit_list(days)
        assert habit_list is not None

    await user.open("/")


async def test_user_db(user: User, habit_user: HabitUser):
    settings.HABITS_STORAGE = StorageType.USER_DATABASE

    @ui.page("/")
    async def page():
        days = await dummy_days(5)
        habit_list = await views.get_or_create_user_habit_list(
            habit_user, views.dummy_habit_list(days)
        )
        assert habit_list is not None

        habit_list = await views.get_user_habit_list(habit_user)
        assert habit_list is not None

    await user.open("/")

    # close db connection after test

    await engine.dispose()


async def test_user_disk(user: User, habit_user: HabitUser):
    settings.HABITS_STORAGE = StorageType.USER_DISK

    @ui.page("/")
    async def page():
        days = await dummy_days(5)
        habit_list = await views.get_or_create_user_habit_list(
            habit_user, views.dummy_habit_list(days)
        )
        assert habit_list is not None

        habit_list = await views.get_user_habit_list(habit_user)
        assert habit_list is not None

    await user.open("/")
    # close db connection after test
    await engine.dispose()
