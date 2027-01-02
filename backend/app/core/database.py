from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.core.config import settings

# 数据库 URL
DATABASE_URL = settings.DATABASE_URL
# 连接参数
connect_args = {}
# 如果数据库 URL 以 sqlite 开头，则设置 check_same_thread 为 False
# check_same_thread 只对 SQLite 有意义。
if DATABASE_URL.startswith("sqlite"):
    connect_args["check_same_thread"] = False

# ⭐ 创建数据库 Engine
# Engine 可以理解成：
# SQLAlchemy 和数据库之间的连接入口。
engine_kwargs: dict = {
    "connect_args": connect_args,
}

# Postgres 等网络库：取连接前探测，降低「池里死连接」导致的偶发 500。
if not DATABASE_URL.startswith("sqlite"):
    engine_kwargs["pool_pre_ping"] = True

engine = create_engine(
    DATABASE_URL,
    **engine_kwargs,
)

# 创建数据库 Session
#
# Session 可以理解成：
# 我们操作数据库时使用的“工作会话”。
# expire_on_commit 可以减少提交后对象属性被自动过期导致的额外数据库访问
SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    expire_on_commit=False,
)
