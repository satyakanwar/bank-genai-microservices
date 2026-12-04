from app.core.app_factory import create_app
from app.core.database import check_db
from app.routers.accounts import internal, router

app = create_app("account-service", "Open accounts, balances, atomic idempotent balance movements",
                 readiness={"database": check_db})
app.include_router(router)
app.include_router(internal)
