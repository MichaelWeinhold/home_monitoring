from pydantic import ValidationError
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from starlette.routing import Mount, Route

from home_platform.ui.api import ROUTES
from home_platform.ui.frontend import Built, Frontend, Secured, security
from home_platform.ui.journal import Around
from home_platform.ui.parts import Parts
from home_platform.ui.queries import query_data


async def around(request: Request) -> Response:
    try:
        chosen = Around.model_validate(query_data(request)).window()
    except ValidationError:
        raise HTTPException(status_code=400) from None
    return RedirectResponse(f"/logs?{chosen.query()}", status_code=303)


def build_app(parts: Parts, frontend: Frontend | None = None) -> Starlette:
    served = [] if frontend is None else [Mount("/", Built(directory=frontend.build, html=True))]
    app = Starlette(
        routes=[*ROUTES, Route("/logs/around", around), *served],
        middleware=[Middleware(Secured, headers=security(frontend))],
    )
    app.state.parts = parts
    return app
