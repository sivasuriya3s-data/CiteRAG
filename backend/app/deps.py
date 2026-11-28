"""FastAPI dependencies: container access, authentication, CSRF check, audit helper."""
from fastapi import Depends, Request

from .container import Container
from .errors import ApiError
from .models import AuditLog, User
from .security import decode_token

COOKIE = "rag_session"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def container(request: Request) -> Container:
    return request.app.state.c


def client_ip(request: Request, c: Container) -> str:
    if c.settings.trust_proxy:                       # only true behind our own nginx
        return request.headers.get("x-real-ip") or "unknown"
    return request.client.host if request.client else "unknown"


def current_user(request: Request, c: Container = Depends(container)) -> User:
    auth = request.headers.get("authorization", "")
    from_cookie = not auth.lower().startswith("bearer ")
    token = request.cookies.get(COOKIE) if from_cookie else auth[7:]
    if not token:
        raise ApiError(401, "not_authenticated", "Please sign in.")
    # CSRF: browsers attach cookies automatically, even to requests started by another site.
    # A custom header can't be set cross-site without a CORS preflight, which we never allow.
    # (SameSite=Strict on the cookie is the second layer.)
    if from_cookie and request.method not in SAFE_METHODS and request.headers.get("x-requested-with") != "fetch":
        raise ApiError(403, "csrf", "Missing X-Requested-With header.")
    user_id = decode_token(token, c.settings.jwt_secret)
    if not user_id:
        raise ApiError(401, "session_expired", "Your session has expired. Please sign in again.")
    with c.session() as db:
        user = db.get(User, user_id)               # loaded every request => deactivation takes effect at once
    if not user or not user.is_active:
        raise ApiError(401, "not_authenticated", "Please sign in.")
    return user


def require_admin(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise ApiError(403, "forbidden", "Admin access required.")
    return user


def audit(c: Container, actor_id: str | None, action: str, ip: str | None = None, **detail) -> None:
    with c.session() as db:
        db.add(AuditLog(user_id=actor_id, action=action, detail=detail, ip=ip))
        db.commit()
