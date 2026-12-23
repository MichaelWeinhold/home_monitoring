from starlette.routing import Route

from home_platform.ui.api import boots, logs, monitor, settings, status

ROUTES: list[Route] = [
    *status.ROUTES,
    *logs.ROUTES,
    *monitor.ROUTES,
    *settings.ROUTES,
    *boots.ROUTES,
]

__all__ = ["ROUTES"]
