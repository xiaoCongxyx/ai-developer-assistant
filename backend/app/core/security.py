from datetime import datetime, timedelta, timezone

import bcrypt
from jose import jwt, JWTError

from app.core.config import settings

ALGORITHM = "HS256"


def hash_password(plain_password: str) -> str:
    """
    把明文密码变成可入库的哈希。

    bcrypt 自带盐，同样明文每次哈希结果不同，但都能被 verify 校验。
    返回 str，方便直接写入 User.password_hash。
    """

    hashed = bcrypt.hashpw(
        plain_password.encode("utf-8"),
        bcrypt.gensalt(),
    )

    return hashed.decode("utf-8")

def verify_password(plain_password: str, password_hash: str) -> bool:
    """
    校验明文是否匹配已存哈希。

    登录时只用这个函数，不要自己拆哈希或比对字符串。
    """

    return bcrypt.checkpw(
        plain_password.encode("utf-8"),
        password_hash.encode("utf-8"),
    )


def create_access_token(subject: str) -> str:
    """
    签发访问令牌。

    subject 一般放用户 id（字符串）。
    过期时间由配置决定，算法与密钥集中在本模块。
    """
    # 过期时间
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES,
    )
    # 载荷
    payload = {
        "sub": subject,
        "exp": expire,
    }
    # 签名
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=ALGORITHM)

def decode_access_token(token: str) -> str | None:
    """
    解析 access token，成功返回 sub（用户 id 字符串），失败返回 None。

    路由层根据 None 统一转 401，不把 jose 异常细节抛给客户端。
    """
    try:
        # 解析
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM])
        # 获取用户 id
        subject = payload.get("sub")
        # 如果用户 id 不存在，返回 None
        if not subject:
            return None
        # 返回用户 id（字符串）
        return str(subject)
    # 解析失败返回 None
    except JWTError:
        return None
