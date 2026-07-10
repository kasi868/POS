"""Aggregate all v1 endpoint routers."""
from fastapi import APIRouter

from app.api.v1.endpoints import (
    auth,
    billing,
    catalog,
    reports,
    returns,
    staff,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(staff.router)
api_router.include_router(catalog.router)
api_router.include_router(billing.router)
api_router.include_router(returns.router)
api_router.include_router(reports.router)
