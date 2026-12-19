from fastapi import Depends, HTTPException, status, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from redis import Redis

from app.core.database import SessionLocal
from app.core.security import decode_access_token
from app.models.user import User

# 定义 HTTPBearer 实例，auto_error=False 表示不自动抛出异常，而是返回 None。
bearer_scheme = HTTPBearer(auto_error=False)

def get_db():
    """
    获取数据库 Session。

    用 FastAPI Depends 管理生命周期：请求开始打开，结束关闭。
    业务路由统一依赖这里，避免每个 api 文件复制一份。
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def get_redis_client(request: Request) -> Redis:
    """从应用状态取复用连接；不再每请求 close。"""
    return request.app.state.redis


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """
    从 Bearer Token 解析当前用户。

    缺 token、token 无效、用户不存在，都返回 401。
    鉴权成功后写入 request.state.user_id，供访问日志关联用户。
    """
    # 检查 token 是否存在且格式正确。
    # 注意：不要写成 not x != "bearer"（双重否定会把合法 Bearer 判成未登录）。
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="未登录",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 解析 token
    user_id = decode_access_token(credentials.credentials)
    # 检查 token 是否有效
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="登录已失效",
            headers={"WWW-Authenticate": "Bearer"},
        )
   
    # 查询用户
    user = db.execute(
        select(User).where(User.id == int(user_id))
    ).scalar_one_or_none()

    # 检查用户是否存在
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户不存在",
            headers={"WWW-Authenticate": "Bearer"},
        )
    # 供 RequestLoggingMiddleware 在 call_next 之后打进访问日志
    request.state.user_id = user.id
    return user