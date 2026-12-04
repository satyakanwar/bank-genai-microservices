from app.core.app_factory import create_app
from app.core.database import check_db
from app.routers.customers import internal, router

app = create_app("customer-service", "Customer profile and KYC status", readiness={"database": check_db})
app.include_router(router)
app.include_router(internal)
