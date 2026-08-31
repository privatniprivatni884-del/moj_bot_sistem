from __future__ import annotations

from src.godfather.routes.ai import routes as ai_routes
from src.godfather.routes.auth import routes as auth_routes
from src.godfather.routes.bots import routes as bots_routes
from src.godfather.routes.health import routes as health_routes
from src.godfather.routes.outcomes_dashboard import outcome_routes
from src.godfather.routes.settings import routes as settings_routes
from src.godfather.routes.web_ui import routes as web_ui_routes

routes = (
    list(health_routes)
    + list(bots_routes)
    + list(settings_routes)
    + list(auth_routes)
    + list(web_ui_routes)
    + list(ai_routes)
    + list(outcome_routes)
)
