# Database Migrations

This project uses Alembic for database schema migrations.

Common commands:

```sh
uv run alembic revision --autogenerate -m "describe change"
uv run alembic upgrade head
```

The migration environment reads `DATABASE_URL` from `beaverhabits.configs.settings`, so it uses the same database target as the application.
