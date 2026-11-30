from ninja import NinjaAPI
from ninja.security import django_auth

from accounts.api import router as accounts_router
from studio.api import router as studio_router
from studio.chat_api import router as chat_router

api = NinjaAPI(title="igen", version="1", auth=django_auth)  # SessionAuth enforces CSRF
api.add_router("/", accounts_router)
api.add_router("/", studio_router)
api.add_router("/", chat_router)
