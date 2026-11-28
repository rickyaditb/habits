import asyncio
import datetime
import json
from copy import deepcopy
from pathlib import Path
from typing import Optional

import aiofiles
from fastapi_users_db_sqlalchemy import UUID_ID
from nicegui import background_tasks, core, observables

from beaverhabits.app.db import User
from beaverhabits.configs import USER_DATA_FOLDER
from beaverhabits.logger import logger
from beaverhabits.storage.dict import DictHabit, DictHabitList, DictRecord
from beaverhabits.storage.storage import UserStorage

KEY_NAME = "data"


class FilePersistentDict(observables.ObservableDict):

    def __init__(
        self, filepath: Path, encoding: Optional[str] = None, *, indent: bool = False
    ) -> None:
        self.filepath = filepath
        self.encoding = encoding
        self.indent = indent
        self._save_lock = asyncio.Lock()
        self._applying_completion = False
        try:
            data = json.loads(filepath.read_text(encoding)) if filepath.exists() else {}
        except Exception as e:
            raise ValueError(f"Could not load storage file {filepath}", e)
        super().__init__(data, on_change=self.backup)

    async def persist(self) -> None:
        """Wait for this state to reach disk and propagate write failures."""
        task = asyncio.create_task(self._write_snapshot(deepcopy(dict(self))))
        task.add_done_callback(
            lambda completed: completed.exception()
            if not completed.cancelled()
            else None
        )
        await asyncio.shield(task)

    async def persist_completion(
        self, habit: DictHabit, day: datetime.date, done: bool, text: str | None
    ) -> DictRecord:
        self._applying_completion = True
        try:
            record = habit._tick_in_memory(day, done, text)
        finally:
            self._applying_completion = False
        await self.persist()
        return record

    async def _write_snapshot(self, snapshot: dict) -> None:
        async with self._save_lock:
            content = json.dumps(snapshot, indent=self.indent)
            await self._write_content(content)

    async def _write_content(self, content: str) -> None:
        self.filepath.parent.mkdir(parents=True, exist_ok=True)
        temp_path = self.filepath.with_suffix(self.filepath.suffix + ".tmp")
        async with aiofiles.open(temp_path, "w", encoding=self.encoding) as f:
            await f.write(content)
        await asyncio.to_thread(temp_path.replace, self.filepath)

    def backup(self) -> None:
        """Back up the data to the given file path."""
        if self._applying_completion:
            return

        if not self.filepath.exists():
            if not self:
                return
            self.filepath.parent.mkdir(exist_ok=True)

        async def backup() -> None:
            try:
                logger.debug(f"Backing up {self.filepath}")
                content = json.dumps(deepcopy(dict(self)), indent=self.indent)
                assert content, "Content to write should not be empty!"
            except Exception as e:
                logger.exception(f"Error while backing up {self.filepath}: {e}")
                return

            logger.debug(f"Writing content length: {len(content)}")
            async with self._save_lock:
                await self._write_content(content)

        if core.loop:
            background_tasks.create_lazy(backup(), name=self.filepath.stem)
        else:
            core.app.on_startup(backup())


class UserDiskStorage(UserStorage[DictHabitList]):
    def __init__(self):
        self.user: dict[UUID_ID, FilePersistentDict] = {}

    def _get_persistent_dict(self, user: User) -> FilePersistentDict:
        if user.id in self.user:
            return self.user[user.id]

        path = Path(f"{USER_DATA_FOLDER}/{str(user.email)}.json")
        d = FilePersistentDict(path, encoding="utf-8")

        # Cache the persistent dict
        self.user[user.id] = d

        return d

    async def get_user_habit_list(self, user: User) -> DictHabitList:
        persistent = self._get_persistent_dict(user)
        data = persistent.get(KEY_NAME)
        if not data:
            raise Exception(
                f"User {user.email} does not have a habit list, cannot load it."
            )
        return DictHabitList(data, persist_completion=persistent.persist_completion)

    async def init_user_habit_list(self, user: User, habit_list: DictHabitList) -> None:
        d = self._get_persistent_dict(user)
        if d.get(KEY_NAME):
            raise Exception(
                f"User {user.email} already has a habit list, cannot save it."
            )

        d[KEY_NAME] = habit_list.data
