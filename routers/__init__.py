from routers.tenders import router as tenders_router
from routers.auth import router as auth_router
from routers.profile import router as profile_router
from routers.analysis import router as analysis_router

__all__ = ["tenders_router", "auth_router", "profile_router", "analysis_router"]