"""Application-state dependency lookup shared by generated REST routes."""

from fastapi import Request

from procuregraph.interfaces.api.routers.errors import ApiError


def require_service(request: Request, name: str) -> object:
    """Return a composition-installed application service or a stable 503 error."""
    try:
        return getattr(request.app.state, name)
    except AttributeError as error:
        raise ApiError(503, "service_unavailable", f"{name} is not configured") from error
