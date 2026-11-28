from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select

from ..container import Container
from ..deps import COOKIE, audit, client_ip, container, current_user
from ..errors import ApiError
from ..models import User
from ..schemas import LoginIn, UserOut
from ..security import DUMMY_HASH, create_token, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=UserOut)
def login(body: LoginIn, request: Request, response: Response, c: Container = Depends(container)):
    ip = client_ip(request, c)
    c.limiter.check(f"login:{ip}", c.settings.login_rate_per_min)      # slows password guessing
    with c.session() as db:
        user = db.scalar(select(User).where(User.email == body.email))
    # Always run one hash verification, so response time doesn't reveal whether the email exists.
    ok = verify_password(body.password, user.password_hash if user else DUMMY_HASH)
    if not (user and ok and user.is_active):
        audit(c, user.id if user else None, "login_failed", ip, email=body.email)
        raise ApiError(401, "invalid_credentials", "Invalid email or password.")
    token = create_token(user.id, c.settings.jwt_secret, c.settings.session_minutes)
    response.set_cookie(COOKIE, token, max_age=c.settings.session_minutes * 60, httponly=True,   # JS can't read it
                        samesite="strict", secure=c.settings.cookie_secure, path="/")
    audit(c, user.id, "login", ip)
    return user


@router.post("/logout", status_code=204)
def logout(response: Response, _: User = Depends(current_user)):
    response.delete_cookie(COOKIE, path="/")


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return user
