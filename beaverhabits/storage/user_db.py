import asyncio
import datetime
from copy import deepcopy
from uuid import UUID
from weakref import WeakValueDictionary

from loguru import logger
from nicegui import background_tasks, core
from nicegui.storage import observables

from beaverhabits.app import crud
from beaverhabits.app.db import User
from beaverhabits.storage.dict import DAY_MASK, DictHabit, DictHabitList, DictRecord
from beaverhabits.storage.storage import UserStorage
from beaverhabits.utils import generate_short_hash

# SQLite does not support row locks. The app serves requests in one worker.
_user_locks: WeakValueDictionary[UUID, asyncio.Lock] = WeakValueDictionary()


def _user_lock(user: User) -> asyncio.Lock:
    lock = _user_locks.get(user.id)
    if lock is None:
        lock = _user_locks[user.id] = asyncio.Lock()
    return lock


class DatabasePersistentDict(observables.ObservableDict):

    def __init__(self, user: User, data: dict) -> None:
        self.user = user
        self._save_lock = _user_lock(user)
        self._applying_completion = False
        super().__init__(data, on_change=self.backup)

    async def persist_completion(
        self, habit: DictHabit, day: datetime.date, done: bool, text: str | None
    ) -> DictRecord:
        async def write() -> DictRecord:
            async with self._save_lock:
                saved = await crud.update_user_habit_completion(
                    self.user, habit.id, day.strftime(DAY_MASK), done, text
                )
                # Updating the live list after commit must not write a stale full snapshot.
                self._applying_completion = True
                try:
                    return habit._apply_saved_record(day, saved)
                finally:
                    self._applying_completion = False

        task = asyncio.create_task(write())
        task.add_done_callback(
            lambda completed: completed.exception()
            if not completed.cancelled()
            else None
        )
        # Shield the accepted write from cancellation of the UI waiter.
        return await asyncio.shield(task)

    def backup(self) -> None:
        if self._applying_completion:
            return

        async def async_backup() -> None:
            try:
                async with self._save_lock:
                    await crud.update_user_habit_list(self.user, deepcopy(dict(self)))
            except Exception as e:
                logger.exception(
                    f"[backup]failed to update habit list for user {self.user.email}: {e}"
                )

        if core.loop and core.loop.is_running():
            background_tasks.create_lazy(
                async_backup(), name=f"backup-{self.user.email}"
            )
        else:
            raise RuntimeError("No event loop found for scheduling backup")


class UserDatabaseStorage(UserStorage[DictHabitList]):
    async def get_user_habit_list(self, user: User) -> DictHabitList:
        async with _user_lock(user):
            user_habit_list = await crud.get_user_habit_list(user)
            if user_habit_list is None:
                raise Exception(f"User habit list not found for user {user.email}")
            data = user_habit_list.data
            # Legacy imports can contain habits without an ID. Give every tab the
            # same persisted ID before it can issue an individual completion update.
            if any("id" not in habit for habit in data.get("habits", [])):
                data = deepcopy(data)
                for habit in data["habits"]:
                    if "id" not in habit:
                        habit["id"] = generate_short_hash(habit["name"])
                await crud.update_user_habit_list(user, data)

            d = DatabasePersistentDict(user, data)
            return DictHabitList(d, persist_completion=d.persist_completion)

    async def init_user_habit_list(self, user: User, habit_list: DictHabitList) -> None:
        user_habit_list = await crud.get_user_habit_list(user)
        if user_habit_list and user_habit_list.data:
            raise Exception(
                f"User habit list already exists for user {user.email}, cannot overwrite"
            )

        await crud.update_user_habit_list(user, habit_list.data)
