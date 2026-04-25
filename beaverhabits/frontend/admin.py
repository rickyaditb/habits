from nicegui import background_tasks, ui

from beaverhabits import views
from beaverhabits.app import crud
from beaverhabits.app.auth import user_get_by_email
from beaverhabits.app.db import User
from beaverhabits.frontend.layout import layout


async def admin_page(user: User):
    with layout(title="Admin"):
        ui.label(f"Current user: {user.email}")
        ui.label(f"Total users: {await crud.get_user_count()}")

        ui.label("Customers:")
        customers = await crud.get_customer_list()
        rows = [
            {
                "email": customer.email,
                "is_pro": customer.activated,
                "created_at": customer.created_at,
                "updated_at": customer.updated_at,
                "customer_id": customer.customer_id,
            }
            for customer in customers
        ]
        ui.table(rows=rows)

        ui.separator()

        user_email = ui.input(label="User email")
        ui.button(
            "Promote to Pro",
            on_click=lambda: background_tasks.create_lazy(
                views.promote_user_to_pro(user_email.value), name="promote_user"
            ),
        )
        ui.button(
            "Demote from Pro",
            on_click=lambda: background_tasks.create_lazy(
                views.promote_user_to_pro(user_email.value, False), name="demote_user"
            ),
        )

        ui.separator()

        async def backfill_missing_history() -> None:
            count = await crud.backfill_completion_history()
            ui.notify(f"Backfilled completion history for {count} users", color="positive")

        async def rebuild_user_history() -> None:
            email = user_email.value.strip()
            if not email:
                ui.notify("User email is required", color="negative")
                return

            target_user = await user_get_by_email(email)
            if target_user is None:
                ui.notify("User not found", color="negative")
                return

            row_count = await crud.rebuild_user_completion_history(target_user)
            ui.notify(
                f"Rebuilt completion history for {email}: {row_count} rows",
                color="positive",
            )

        ui.button(
            "Backfill Missing History",
            on_click=lambda: background_tasks.create_lazy(
                backfill_missing_history(), name="backfill_missing_history"
            ),
        )
        ui.button(
            "Rebuild User History",
            on_click=lambda: background_tasks.create_lazy(
                rebuild_user_history(), name="rebuild_user_history"
            ),
        )
