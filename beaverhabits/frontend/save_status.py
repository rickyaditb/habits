from collections.abc import Callable
from datetime import date

from nicegui import ui

from beaverhabits.frontend.components import habit_tick
from beaverhabits.logger import logger
from beaverhabits.storage.storage import Habit

type CompletionKey = tuple[str, date]
type CompletionChange = tuple[Habit, bool, Callable[[], None] | None]

SAVING = "Saving changes"
SAVED = "Changes saved"
FAILED = "Save failed. Retry saving changes"


class CompletionSaveStatus:
    def __init__(self) -> None:
        self.pending: dict[CompletionKey, CompletionChange] = {}
        self.failed: dict[CompletionKey, CompletionChange] = {}
        self.saving = False
        self.dismiss_timer: ui.timer | None = None

    def render(self) -> None:
        with ui.element("div").classes(
            "grid place-items-center size-11 pointer-events-none"
        ) as container:
            self.container = container
            self.announcement = ui.label().classes("sr-only").props(
                'role="status" aria-atomic="true"'
            )
            self.spinner = ui.spinner(type="oval", size="18px", color=None).props(
                'aria-hidden="true"'
            ).classes("pointer-events-auto text-neutral-700 dark:text-neutral-300")
            self.spinner.tooltip(SAVING)
            self.saved_icon = ui.icon("sym_o_check", size="20px").classes(
                "pointer-events-auto text-emerald-700 dark:text-emerald-400"
            ).props('aria-hidden="true"')
            self.saved_icon.tooltip(SAVED)
            self.retry_button = ui.button(
                icon="sym_o_error", color=None, on_click=self.retry
            ).props(f'flat round aria-label="{FAILED}"').classes(
                "pointer-events-auto size-11 text-red-700 dark:text-red-400"
            ).mark("retry-completion-save")
            self.retry_button.tooltip("Save failed. Retry")
        self._show("")

    def _show(self, message: str) -> None:
        if self.container.is_deleted:
            return
        if self.dismiss_timer:
            self.dismiss_timer.cancel()
            self.dismiss_timer = None
        self.announcement.text = message
        self.spinner.set_visibility(message == SAVING)
        self.saved_icon.set_visibility(message == SAVED)
        self.retry_button.set_visibility(message == FAILED)
        if message == SAVED:
            with self.container:
                self.dismiss_timer = ui.timer(2, lambda: self._show(""), once=True)

    async def save(
        self, habit: Habit, day: date, done: bool, refresh: Callable[[], None] | None
    ) -> None:
        key = (str(habit.id), day)
        self.failed.pop(key, None)
        self.pending[key] = (habit, done, refresh)
        await self._save_pending()

    async def retry(self) -> None:
        self.pending.update(self.failed)
        self.failed.clear()
        await self._save_pending()

    async def _save_pending(self) -> None:
        if self.saving or not self.pending:
            return
        self.saving = True
        self._show(SAVING)
        refresh = None
        try:
            while self.pending:
                key = next(iter(self.pending))
                change = self.pending.pop(key)
                habit, done, refresh_after_save = change
                _, day = key
                try:
                    await habit_tick(habit, day, done)
                except Exception:
                    logger.exception("Failed to save habit {} for {}", habit.id, day)
                    if key not in self.pending:
                        self.failed[key] = change
                else:
                    refresh = refresh_after_save or refresh
        finally:
            self.saving = False

        self._show(FAILED if self.failed else SAVED)
        if refresh and not self.container.is_deleted:
            refresh()
