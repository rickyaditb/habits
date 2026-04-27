"""initial schema

Revision ID: 202604270001
Revises:
Create Date: 2026-04-27
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from fastapi_users_db_sqlalchemy.generics import GUID

revision: str = "202604270001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "user",
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", GUID(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("hashed_password", sa.String(length=1024), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("is_superuser", sa.Boolean(), nullable=False),
        sa.Column("is_verified", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_user_email"), "user", ["email"], unique=True)

    op.create_table(
        "customer",
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("email", sa.String(), nullable=False),
        sa.Column("customer_id", sa.String(), nullable=False),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("activated", sa.Boolean(), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_customer_customer_id"), "customer", ["customer_id"], unique=True)
    op.create_index(op.f("ix_customer_email"), "customer", ["email"], unique=True)
    op.create_index(op.f("ix_customer_id"), "customer", ["id"], unique=False)
    op.create_index(op.f("ix_customer_provider"), "customer", ["provider"], unique=False)

    op.create_table(
        "completion_history",
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", GUID(), nullable=False),
        sa.Column("habit_id", sa.String(), nullable=False),
        sa.Column("habit_name", sa.String(), nullable=False),
        sa.Column("day", sa.DateTime(timezone=False), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("text", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_completion_history_completed_at"), "completion_history", ["completed_at"], unique=False)
    op.create_index(op.f("ix_completion_history_day"), "completion_history", ["day"], unique=False)
    op.create_index(op.f("ix_completion_history_habit_id"), "completion_history", ["habit_id"], unique=False)
    op.create_index(op.f("ix_completion_history_habit_name"), "completion_history", ["habit_name"], unique=False)
    op.create_index(op.f("ix_completion_history_id"), "completion_history", ["id"], unique=False)
    op.create_index(op.f("ix_completion_history_user_id"), "completion_history", ["user_id"], unique=False)
    op.create_index("ix_completion_history_user_completed_at", "completion_history", ["user_id", "completed_at"], unique=False)
    op.create_index("ix_completion_history_user_habit_completed_at", "completion_history", ["user_id", "habit_id", "completed_at"], unique=False)

    op.create_table(
        "habit_list",
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("user_id", GUID(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_habit_list_id"), "habit_list", ["id"], unique=False)
    op.create_index(op.f("ix_habit_list_user_id"), "habit_list", ["user_id"], unique=False)

    op.create_table(
        "user_api_tokens",
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("token", sa.String(), nullable=False),
        sa.Column("user_id", GUID(), nullable=True),
        sa.Column("name", sa.String(), nullable=True),
        sa.Column("extra", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_user_api_tokens_id"), "user_api_tokens", ["id"], unique=False)
    op.create_index(op.f("ix_user_api_tokens_token"), "user_api_tokens", ["token"], unique=True)
    op.create_index(op.f("ix_user_api_tokens_user_id"), "user_api_tokens", ["user_id"], unique=True)

    op.create_table(
        "user_configs",
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", GUID(), nullable=True),
        sa.Column("config_data", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_user_configs_id"), "user_configs", ["id"], unique=False)
    op.create_index(op.f("ix_user_configs_user_id"), "user_configs", ["user_id"], unique=False)

    op.create_table(
        "user_images",
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("unique_id", GUID(), nullable=False),
        sa.Column("user_id", GUID(), nullable=True),
        sa.Column("blob", sa.LargeBinary(), nullable=False),
        sa.Column("extra", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_user_images_id"), "user_images", ["id"], unique=False)
    op.create_index(op.f("ix_user_images_unique_id"), "user_images", ["unique_id"], unique=True)
    op.create_index(op.f("ix_user_images_user_id"), "user_images", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_user_images_user_id"), table_name="user_images")
    op.drop_index(op.f("ix_user_images_unique_id"), table_name="user_images")
    op.drop_index(op.f("ix_user_images_id"), table_name="user_images")
    op.drop_table("user_images")
    op.drop_index(op.f("ix_user_configs_user_id"), table_name="user_configs")
    op.drop_index(op.f("ix_user_configs_id"), table_name="user_configs")
    op.drop_table("user_configs")
    op.drop_index(op.f("ix_user_api_tokens_user_id"), table_name="user_api_tokens")
    op.drop_index(op.f("ix_user_api_tokens_token"), table_name="user_api_tokens")
    op.drop_index(op.f("ix_user_api_tokens_id"), table_name="user_api_tokens")
    op.drop_table("user_api_tokens")
    op.drop_index(op.f("ix_habit_list_user_id"), table_name="habit_list")
    op.drop_index(op.f("ix_habit_list_id"), table_name="habit_list")
    op.drop_table("habit_list")
    op.drop_index("ix_completion_history_user_habit_completed_at", table_name="completion_history")
    op.drop_index("ix_completion_history_user_completed_at", table_name="completion_history")
    op.drop_index(op.f("ix_completion_history_user_id"), table_name="completion_history")
    op.drop_index(op.f("ix_completion_history_id"), table_name="completion_history")
    op.drop_index(op.f("ix_completion_history_habit_name"), table_name="completion_history")
    op.drop_index(op.f("ix_completion_history_habit_id"), table_name="completion_history")
    op.drop_index(op.f("ix_completion_history_day"), table_name="completion_history")
    op.drop_index(op.f("ix_completion_history_completed_at"), table_name="completion_history")
    op.drop_table("completion_history")
    op.drop_index(op.f("ix_customer_provider"), table_name="customer")
    op.drop_index(op.f("ix_customer_id"), table_name="customer")
    op.drop_index(op.f("ix_customer_email"), table_name="customer")
    op.drop_index(op.f("ix_customer_customer_id"), table_name="customer")
    op.drop_table("customer")
    op.drop_index(op.f("ix_user_email"), table_name="user")
    op.drop_table("user")
