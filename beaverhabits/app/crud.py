import contextlib
import datetime
import uuid
from copy import deepcopy
from typing import Sequence
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.orm import selectinload

from beaverhabits.logger import logger

from .db import (
    CompletionHistoryModel,
    HabitListModel,
    User,
    UserApiTokenModel,
    UserConfigsModel,
    UserIdentityModel,
    UserNoteImageModel,
    get_async_session,
)

get_async_session_context = contextlib.asynccontextmanager(get_async_session)


def _normalize_page(page: int) -> int:
    return max(1, page)


def _normalize_page_size(page_size: int) -> int:
    return min(100, max(1, page_size))


def _parse_history_rows(data: dict) -> list[dict]:
    rows: list[dict] = []
    for habit in data.get("habits", []):
        habit_id = habit.get("id")
        habit_name = habit.get("name", "")
        if not habit_id or not habit_name:
            continue

        for record in habit.get("records", []):
            if not record.get("done"):
                continue

            day_raw = record.get("day")
            if not day_raw:
                continue

            try:
                day = datetime.datetime.strptime(day_raw, "%Y-%m-%d")
            except ValueError:
                logger.warning(f"[CRUD] Invalid history day: {day_raw}")
                continue

            completed_at_raw = record.get("completed_at")
            completed_at = None
            if completed_at_raw:
                try:
                    completed_at = datetime.datetime.fromisoformat(completed_at_raw)
                except ValueError:
                    logger.warning(
                        f"[CRUD] Invalid completed_at for habit {habit_id}: {completed_at_raw}"
                    )

            rows.append(
                {
                    "habit_id": str(habit_id),
                    "habit_name": habit_name,
                    "day": day,
                    "completed_at": completed_at,
                    "text": record.get("text"),
                }
            )

    return rows


async def rebuild_completion_history(session, user: User, data: dict) -> None:
    await session.execute(
        delete(CompletionHistoryModel).where(CompletionHistoryModel.user_id == user.id)
    )

    rows = _parse_history_rows(data)
    if rows:
        session.add_all(
            CompletionHistoryModel(user_id=user.id, **row) for row in rows
        )


async def backfill_completion_history() -> int:
    async with get_async_session_context() as session:
        stmt = select(HabitListModel).options(selectinload(HabitListModel.user))
        result = await session.execute(stmt)
        habit_lists = result.scalars().all()

        backfilled_count = 0
        for habit_list in habit_lists:
            existing_history_stmt = (
                select(func.count())
                .select_from(CompletionHistoryModel)
                .where(CompletionHistoryModel.user_id == habit_list.user_id)
            )
            existing_history_count = (await session.execute(existing_history_stmt)).scalar_one()
            if existing_history_count > 0:
                continue

            if not habit_list.user:
                logger.warning(
                    f"[CRUD] Habit list {habit_list.id} has no attached user, skipping history backfill"
                )
                continue

            rows = _parse_history_rows(habit_list.data)
            if not rows:
                continue

            session.add_all(
                CompletionHistoryModel(user_id=habit_list.user_id, **row)
                for row in rows
            )
            backfilled_count += 1

        if backfilled_count:
            await session.commit()

        logger.info(f"[CRUD] Completion history backfilled for {backfilled_count} users")
        return backfilled_count


async def rebuild_user_completion_history(user: User) -> int:
    async with get_async_session_context() as session:
        stmt = select(HabitListModel).where(HabitListModel.user_id == user.id)
        result = await session.execute(stmt)
        habit_list = result.scalar_one_or_none()
        if habit_list is None:
            return 0

        rows = _parse_history_rows(habit_list.data)
        await rebuild_completion_history(session, user, habit_list.data)
        await session.commit()
        logger.info(
            f"[CRUD] Rebuilt completion history for user {user.email}: {len(rows)} rows"
        )
        return len(rows)


async def update_user_habit_list(user: User, data: dict) -> None:
    async with get_async_session_context() as session:
        assert data, "Habit list data cannot be empty"

        stmt = select(HabitListModel).where(HabitListModel.user_id == user.id)
        result = await session.execute(stmt)
        habit_list = result.scalar()
        logger.info(f"[CRUD] User {user.id} habit list query")

        if not habit_list:
            session.add(
                HabitListModel(data=data, user_id=user.id),
            )
            await rebuild_completion_history(session, user, data)
            await session.commit()
            logger.info(f"[CRUD] User {user.id} habit list created")
            return

        if habit_list.data == data:
            logger.warning(f"[CRUD] User {user.id} habit list unchanged")
            return

        habit_list.data = data
        await rebuild_completion_history(session, user, data)
        await session.commit()
        logger.info(f"[CRUD] User {user.id} habit list updated")


async def update_user_habit_completion(
    user: User,
    habit_id: str,
    day: str,
    done: bool,
    text: str | None,
) -> dict:
    """Apply one explicit completion to the latest list and rebuild history atomically."""
    async with get_async_session_context() as session:
        stmt = (
            select(HabitListModel)
            .where(HabitListModel.user_id == user.id)
            .with_for_update()
        )
        result = await session.execute(stmt)
        habit_list = result.scalar_one_or_none()
        if habit_list is None:
            raise ValueError(f"Habit list not found for user {user.email}")

        data = deepcopy(habit_list.data)
        habit = next((h for h in data.get("habits", []) if h.get("id") == habit_id), None)
        if habit is None:
            raise ValueError(f"Habit {habit_id} not found for user {user.email}")
        record = next((r for r in habit.get("records", []) if r.get("day") == day), None)
        if record is None:
            record = {"day": day, "done": False}
            habit.setdefault("records", []).append(record)
        was_done = record.get("done", False)
        record["done"] = done
        if done and not was_done:
            record["completed_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        if text is not None:
            record["text"] = text

        if habit_list.data != data:
            habit_list.data = data
            await rebuild_completion_history(session, user, data)
            await session.commit()
        return record


async def get_user_habit_list(user: User) -> HabitListModel | None:
    async with get_async_session_context() as session:
        stmt = select(HabitListModel).where(HabitListModel.user_id == user.id)
        result = await session.execute(stmt)
        logger.info(f"[CRUD] User {user.id} habit list query")
        return result.scalar()


async def get_habit_history_page(
    user: User,
    habit_id: str,
    page: int,
    page_size: int,
) -> tuple[list[CompletionHistoryModel], int]:
    page = _normalize_page(page)
    page_size = _normalize_page_size(page_size)

    async with get_async_session_context() as session:
        count_stmt = select(func.count()).select_from(CompletionHistoryModel).where(
            CompletionHistoryModel.user_id == user.id,
            CompletionHistoryModel.habit_id == habit_id,
        )
        total_count = (await session.execute(count_stmt)).scalar_one()

        stmt = (
            select(CompletionHistoryModel)
            .where(
                CompletionHistoryModel.user_id == user.id,
                CompletionHistoryModel.habit_id == habit_id,
            )
            .order_by(
                CompletionHistoryModel.completed_at.desc().nullslast(),
                CompletionHistoryModel.day.desc(),
            )
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        result = await session.execute(stmt)
        return result.scalars().all(), total_count


async def get_global_history_page(
    user: User,
    page: int,
    page_size: int,
) -> tuple[list[CompletionHistoryModel], int]:
    page = _normalize_page(page)
    page_size = _normalize_page_size(page_size)

    async with get_async_session_context() as session:
        count_stmt = select(func.count()).select_from(CompletionHistoryModel).where(
            CompletionHistoryModel.user_id == user.id,
        )
        total_count = (await session.execute(count_stmt)).scalar_one()

        stmt = (
            select(CompletionHistoryModel)
            .where(CompletionHistoryModel.user_id == user.id)
            .order_by(
                CompletionHistoryModel.completed_at.desc().nullslast(),
                CompletionHistoryModel.day.desc(),
                CompletionHistoryModel.habit_name.asc(),
            )
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        result = await session.execute(stmt)
        return result.scalars().all(), total_count


async def get_user_count() -> int:
    async with get_async_session_context() as session:
        stmt = select(User)
        result = await session.execute(stmt)
        user_count = len(result.all())
        logger.info(f"[CRUD] User count query: {user_count}")
        return user_count


async def get_user_list() -> Sequence[User]:
    async with get_async_session_context() as session:
        stmt = select(User).order_by(User.updated_at.desc())
        result = await session.execute(stmt)
        user_list = result.scalars().all()
        logger.info(f"[CRUD] User list query: {len(user_list)}")
        return user_list


async def get_customer_list() -> Sequence[UserIdentityModel]:
    async with get_async_session_context() as session:
        # Sorted by updated desc
        stmt = select(UserIdentityModel).order_by(UserIdentityModel.updated_at.desc())
        result = await session.execute(stmt)
        customer_list = result.scalars().all()
        logger.info(f"[CRUD] Customer list query: {customer_list}")
        return customer_list


async def get_user_identity(email: str) -> UserIdentityModel | None:
    async with get_async_session_context() as session:
        stmt = select(UserIdentityModel).where(UserIdentityModel.email == email)
        result = await session.execute(stmt)
        user_identity = result.scalar()
        logger.info(f"[CRUD] User identity query: {user_identity}")
        return user_identity


async def get_user_identity_by_id(
    customer_id: str,
) -> UserIdentityModel | None:
    async with get_async_session_context() as session:
        stmt = select(UserIdentityModel).where(
            UserIdentityModel.customer_id == customer_id
        )
        result = await session.execute(stmt)
        user_identity = result.scalar()
        logger.info(f"[CRUD] User identity query: {user_identity}")
        return user_identity


async def get_or_create_user_identity(
    email: str, customer_id: str, provider: str, data: dict
) -> UserIdentityModel:
    async with get_async_session_context() as session:
        stmt = select(UserIdentityModel).where(
            UserIdentityModel.email == email,
            UserIdentityModel.customer_id == customer_id,
        )
        result = await session.execute(stmt)
        user_identity = result.scalar()

        if not user_identity:
            user_identity = UserIdentityModel(
                email=email,
                customer_id=customer_id,
                provider=provider,
                data=data,
            )
            session.add(user_identity)
            await session.commit()
            logger.info(f"[CRUD] User identity created: {user_identity}")
        else:
            logger.info(f"[CRUD] User identity query: {user_identity}")

        return user_identity


async def update_user_identity(customer_id: str, data: dict, activate: bool) -> None:
    async with get_async_session_context() as session:
        stmt = select(UserIdentityModel).where(
            UserIdentityModel.customer_id == customer_id
        )
        result = await session.execute(stmt)
        user_identity = result.scalar()
        if not user_identity:
            raise ValueError(f"User identity with customer_id {customer_id} not found")

        user_identity.data = data
        user_identity.activated = activate
        await session.commit()
        logger.info(f"[CRUD] User identity updated: {user_identity}")


async def get_user_configs(user: User) -> dict | None:
    async with get_async_session_context() as session:
        stmt = select(UserConfigsModel).where(UserConfigsModel.user_id == user.id)
        result = await session.execute(stmt)
        user_configs = result.scalar()
        if user_configs:
            return user_configs.config_data
        return None


async def update_user_configs(user: User, config_data: dict) -> None:
    async with get_async_session_context() as session:
        stmt = select(UserConfigsModel).where(UserConfigsModel.user_id == user.id)
        result = await session.execute(stmt)
        user_configs = result.scalar()

        if not user_configs:
            user_configs = UserConfigsModel(user_id=user.id, config_data=config_data)
            session.add(user_configs)
            await session.commit()
            return

        if user_configs.config_data == config_data:
            logger.warning(f"[CRUD] User {user.id} configs unchanged")
            return

        user_configs.config_data = {**user_configs.config_data, **config_data}
        await session.commit()


async def save_user_image(user: User, image: bytes) -> UserNoteImageModel:
    async with get_async_session_context() as session:
        user_image = UserNoteImageModel(
            unique_id=uuid.uuid4(), user_id=user.id, blob=image
        )
        session.add(user_image)
        await session.commit()
        logger.info(f"[CRUD] User {user} image saved: {user_image.unique_id}")
        return user_image


async def get_user_image(uuid: UUID, user: User) -> UserNoteImageModel | None:
    async with get_async_session_context() as session:
        stmt = select(UserNoteImageModel).where(
            UserNoteImageModel.unique_id == uuid, UserNoteImageModel.user_id == user.id
        )
        result = await session.execute(stmt)
        user_image = result.scalar()
        if user_image:
            logger.info(f"[CRUD] User {user} image retrieved: {user_image.unique_id}")
        else:
            logger.warning(f"[CRUD] User {user.id} image not found: {uuid}")
        return user_image


async def get_user_api_token(user: User) -> str | None:
    async with get_async_session_context() as session:
        stmt = select(UserApiTokenModel).where(UserApiTokenModel.user_id == user.id)
        result = await session.execute(stmt)
        token_model = result.scalar()
        if token_model:
            return token_model.token
        return None


async def create_user_api_token(user: User) -> str:
    import secrets

    token = secrets.token_urlsafe(32)
    async with get_async_session_context() as session:
        token_model = UserApiTokenModel(token=token, user_id=user.id)
        session.add(token_model)
        await session.commit()
        logger.info(f"[CRUD] User {user.id} API token created")
        return token


async def reset_user_api_token(user: User) -> str:
    import secrets

    new_token = secrets.token_urlsafe(32)
    async with get_async_session_context() as session:
        stmt = select(UserApiTokenModel).where(UserApiTokenModel.user_id == user.id)
        result = await session.execute(stmt)
        token_model = result.scalar()
        if token_model:
            token_model.token = new_token
            await session.commit()
            logger.info(f"[CRUD] User {user.id} API token reset")
        else:
            token_model = UserApiTokenModel(token=new_token, user_id=user.id)
            session.add(token_model)
            await session.commit()
            logger.info(f"[CRUD] User {user.id} API token created (via reset)")
        return new_token


async def delete_user_api_token(user: User) -> None:
    async with get_async_session_context() as session:
        stmt = select(UserApiTokenModel).where(UserApiTokenModel.user_id == user.id)
        result = await session.execute(stmt)
        token_model = result.scalar()
        if token_model:
            await session.delete(token_model)
            await session.commit()
            logger.info(f"[CRUD] User {user.id} API token deleted")


async def get_user_by_api_token(token: str) -> User | None:
    async with get_async_session_context() as session:
        stmt = select(UserApiTokenModel).where(UserApiTokenModel.token == token)
        result = await session.execute(stmt)
        token_model = result.scalar()
        if token_model:
            user_stmt = select(User).where(User.id == token_model.user_id)
            user_result = await session.execute(user_stmt)
            return user_result.scalar()
        return None
