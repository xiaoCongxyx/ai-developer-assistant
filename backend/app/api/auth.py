from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.core.rate_limit import (
    clear_login_failures,
    ensure_login_not_blocked,
    record_login_failure,
)
from app.core.redis_client import get_redis
from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User
from app.schemas.auth import (
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(data: RegisterRequest, db: Session = Depends(get_db)):
    """
    注册新用户。

    用户名、邮箱唯一；密码经 bcrypt 后再入库。
    """
    # 检查用户名是否已存在
    if db.execute(select(User).where(User.username == data.username)).scalar_one_or_none():
        raise HTTPException(status_code=400, detail="用户名已存在")

    # 检查邮箱是否已存在
    if db.execute(select(User).where(User.email == data.email)).scalar_one_or_none():
        raise HTTPException(status_code=400, detail="邮箱已存在")

    # 创建用户
    user = User(
        username=data.username,
        email=data.email,
        password_hash=hash_password(data.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    return user


@router.post("/login", response_model=TokenResponse)
def login(data: LoginRequest, db: Session = Depends(get_db)):
    """
    用户名密码登录。

    校验失败统一返回 401，避免泄露「用户存不存在」。
    同一用户名短时间失败过多返回 429（Redis 计数；Redis 异常时放行）。
    """
    redis_client = get_redis()
    try:
        ensure_login_not_blocked(redis_client, data.username)

        user = db.execute(
            select(User).where(User.username == data.username)
        ).scalar_one_or_none()

        if user is None or not verify_password(data.password, user.password_hash):
            record_login_failure(redis_client, data.username)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="用户名或密码错误",
            )

        clear_login_failures(redis_client, data.username)
        token = create_access_token(subject=str(user.id))
        return TokenResponse(access_token=token)
    finally:
        redis_client.close()


@router.get("/me", response_model=UserResponse)
def read_me(current_user: User = Depends(get_current_user)):
    """返回当前登录用户。用来验证 Bearer 鉴权是否打通。"""
    return current_user
