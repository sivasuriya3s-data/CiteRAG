from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..container import Container
from ..deps import audit, client_ip, container, require_admin
from ..errors import ApiError
from ..models import User
from ..schemas import UserCreate, UserOut
from ..security import hash_password

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/users", response_model=list[UserOut])
def list_users(_: User = Depends(require_admin), c: Container = Depends(container)):
    with c.session() as db:
        return db.scalars(select(User).order_by(User.created_at)).all()


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(body: UserCreate, request: Request, admin: User = Depends(require_admin),
                c: Container = Depends(container)):
    with c.session() as db:
        user = User(email=body.email, password_hash=hash_password(body.password), role=body.role)
        db.add(user)
        try:
            db.commit()
        except IntegrityError:
            raise ApiError(409, "duplicate", "A user with this email already exists.")
    audit(c, admin.id, "user_create", client_ip(request, c), target_user_id=user.id, role=user.role)
    return user


@router.post("/users/{user_id}/activate", status_code=204)
def activate(user_id: str, request: Request, admin: User = Depends(require_admin), c: Container = Depends(container)):
    with c.session() as db:
        user = db.get(User, user_id)
        if not user:
            raise ApiError(404, "not_found", "User not found.")
        user.is_active = True
        db.commit()
    audit(c, admin.id, "user_activate", client_ip(request, c), target_user_id=user_id)


@router.post("/users/{user_id}/deactivate", status_code=204)
def deactivate(user_id: str, request: Request, admin: User = Depends(require_admin),
               c: Container = Depends(container)):
    if user_id == admin.id:
        raise ApiError(400, "invalid_request", "You cannot deactivate yourself.")
    with c.session() as db:
        user = db.get(User, user_id)
        if not user:
            raise ApiError(404, "not_found", "User not found.")
        user.is_active = False
        db.commit()
    audit(c, admin.id, "user_deactivate", client_ip(request, c), target_user_id=user_id)
