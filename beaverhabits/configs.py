import calendar
import logging
from enum import Enum
from typing import Self

import dotenv
from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings

logging.getLogger("niceGUI").setLevel(logging.INFO)
dotenv.load_dotenv()

USER_DATA_FOLDER = ".user"


class StorageType(Enum):
    SESSION = "SESSION"
    USER_DATABASE = "DATABASE"
    USER_DISK = "USER_DISK"


class TagSelectionMode(Enum):
    SINGLE = "SINGLE"
    MULTI = "MULTI"


class Settings(BaseSettings):
    ENV: str = "dev"
    DEBUG: bool = False

    # SaaS
    APP_URL: str = ""
    SENTRY_DSN: str = ""
    HIGHLIGHT_KEY: str = ""
    ADMIN_EMAIL: str = ""
    UMAMI_ANALYTICS_ID: str = ""
    UMAMI_SCRIPT_URL: str = "https://cloud.umami.is/script.js"
    ENABLE_PLAN: bool = False
    MAX_HABIT_COUNT: int = 5
    PADDLE_SANDBOX: bool = True
    PADDLE_CLIENT_SIDE_TOKEN: str = ""
    PADDLE_API_TOKEN: str = ""
    PADDLE_PRODUCT_ID: str = ""
    PADDLE_PRICE_ID: str = ""
    PADDLE_CALLBACK_KEY: str = ""
    HIGHLIGHT_IO_PROJECT_ID: str = ""

    # Email
    SMTP_EMAIL_USERNAME: str = ""
    SMTP_EMAIL_PASSWORD: str = ""

    # NiceGUI
    NICEGUI_STORAGE_SECRET: str = "dev"
    GUI_MOUNT_PATH: str = "/gui"
    DEMO_MOUNT_PATH: str = "/demo"
    DARK_MODE: bool | None = None
    ACCESS_LOG: bool = False
    METRICS_CACHE_SECONDS: float = 15.0
    METRICS_INCLUDE_OBJECT_COUNT: bool = False

    # Storage
    HABITS_STORAGE: StorageType = StorageType.USER_DATABASE
    DATABASE_URL: str = f"sqlite+aiosqlite:///./{USER_DATA_FOLDER}/habits.db"
    MAX_USER_COUNT: int = -1
    JWT_SECRET: str = "SECRET"
    JWT_LIFETIME_SECONDS: int = 0

    # Auth
    TRUSTED_EMAIL_HEADER: str = ""
    TRUSTED_LOCAL_EMAIL: str = ""
    RESET_PASSWORD_TOKEN_SECRET: str = ""
    RESET_PASSWORD_TOKEN_LIFETIME_SECONDS: int = 60 * 60  # 1 hour
    REQUIRE_ADMIN_FOR_REGISTRATION: bool = False  # Require admin auth to register users

    # Customization
    FIRST_DAY_OF_WEEK: int = calendar.MONDAY
    # Set to 0-6 to align today to specific day of week, e.g., 0 for Monday
    ALIGN_TODAY_TO_DAY_OF_WEEK: int | None = None
    ENABLE_IOS_STANDALONE: bool = True
    TAG_SELECTION_MODE: TagSelectionMode = TagSelectionMode.MULTI
    ENABLE_TAG_FILTERS: bool = True

    INDEX_SHOW_HABIT_COUNT: bool = False
    INDEX_SHOW_HABIT_STREAK: bool = False
    INDEX_HABIT_NAME_COLUMNS: int = 5
    INDEX_HABIT_DATE_COLUMNS: int = 5
    INDEX_HABIT_DATE_REVERSE: bool = False

    HABIT_SHOW_EVERY_DAY_STREAKS: bool = False

    DAILY_NOTE_MAX_LENGTH: int = 1024
    DEFAULT_COMPLETION_STATUS_LIST: list[str] = ["yes", "no"]

    # Backup inverval(in seconds), default is oneday
    ENABLE_DAILY_BACKUP: bool = False
    DAILY_BACKUP_INTERVAL: int = 60 * 60 * 24

    # Get your Google Client ID from the Google Cloud Console.
    # See https://developers.google.com/identity/gsi/web/guides/get-google-api-clientid#get_your_google_api_client_id.
    # For local development, you should add http://localhost:8080 to the authorized JavaScript origins.
    # In production, you should add the domain of your website to the authorized JavaScript origins.
    # Make sure you include <origin>/google/auth in "Authorized redirect URIs".
    GOOGLE_ONE_TAP_CLIENT_ID: str = ""
    GOOGLE_ONE_TAP_ENABLED: bool = False
    GOOGLE_ONE_TAP_CALLBACK_URL: str = ""

    @field_validator("FIRST_DAY_OF_WEEK")
    @classmethod
    def validate_first_day_of_week(cls, value: int) -> int:
        if value < calendar.MONDAY or value > calendar.SUNDAY:
            raise ValueError("FIRST_DAY_OF_WEEK must be between 0 and 6")
        return value

    @field_validator("ALIGN_TODAY_TO_DAY_OF_WEEK")
    @classmethod
    def validate_align_today_to_day_of_week(cls, value: int | None) -> int | None:
        if value is not None and (value < calendar.MONDAY or value > calendar.SUNDAY):
            raise ValueError("ALIGN_TODAY_TO_DAY_OF_WEEK must be between 0 and 6")
        return value

    @field_validator(
        "INDEX_HABIT_NAME_COLUMNS",
        "INDEX_HABIT_DATE_COLUMNS",
        "DAILY_NOTE_MAX_LENGTH",
        "DAILY_BACKUP_INTERVAL",
    )
    @classmethod
    def validate_positive_int(cls, value: int) -> int:
        if value < 1:
            raise ValueError("value must be greater than 0")
        return value

    @field_validator("METRICS_CACHE_SECONDS")
    @classmethod
    def validate_non_negative_float(cls, value: float) -> float:
        if value < 0:
            raise ValueError("METRICS_CACHE_SECONDS must be greater than or equal to 0")
        return value

    @model_validator(mode="after")
    def validate_production_secrets(self) -> Self:
        if not self.is_dev():
            if self.JWT_SECRET == "SECRET":
                raise ValueError("JWT_SECRET must be configured outside dev")
            if self.NICEGUI_STORAGE_SECRET == "dev":
                raise ValueError("NICEGUI_STORAGE_SECRET must be configured outside dev")

        if self.REQUIRE_ADMIN_FOR_REGISTRATION and not self.ADMIN_EMAIL:
            raise ValueError(
                "ADMIN_EMAIL must be set when REQUIRE_ADMIN_FOR_REGISTRATION is enabled"
            )

        if self.TRUSTED_EMAIL_HEADER and not self.APP_URL and not self.is_dev():
            raise ValueError("APP_URL must be set when TRUSTED_EMAIL_HEADER is enabled")

        return self

    def is_dev(self) -> bool:
        return self.ENV == "dev"

    def is_trusted_env(self) -> str:
        return self.TRUSTED_LOCAL_EMAIL


settings = Settings()
