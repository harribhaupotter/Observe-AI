"""Labelling for endpoints that serve sample data.

The analytics, monitoring, security and settings routers return generated or
in-memory sample values. ``DemoDataMiddleware`` adds ``X-Data-Source: demo`` to
their responses so clients can label them, and ``DEMO_TAG`` marks them in the
OpenAPI docs.
"""

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

DEMO_TAG = "demo data"
DEMO_PREFIXES = tuple(
    f"/api/v1/{name}" for name in ("analytics", "monitoring", "security", "settings")
)


class DemoDataMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        if request.url.path.startswith(DEMO_PREFIXES):
            response.headers["X-Data-Source"] = "demo"
        return response
