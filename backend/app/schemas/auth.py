from datetime import datetime

from pydantic import BaseModel, EmailStr, Field

class RegisterRequest(BaseModel):
    """注册请求。密码只在服务端哈希，不会原样返回。"""

    username: str = Field(..., min_length=3, max_length=50)
    email: EmailStr
    password: str = Field(..., min_length=8)

class UserResponse(BaseModel):
    """对外用户画像。故意不含 password_hash。"""

    id: int
    username: str
    email: EmailStr
    created_at: datetime

    # 让 Pydantic 自动从数据库模型转换到响应模型。
    model_config = {"from_attributes": True}


class LoginRequest(BaseModel):
    """登录请求。用用户名 + 密码换 token。"""

    username: str
    password: str


class TokenResponse(BaseModel):
    """登录成功后的令牌。"""

    access_token: str
    token_type: str = "bearer"