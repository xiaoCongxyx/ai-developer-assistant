#!/bin/sh
set -e
# Compose 里 api 依赖 postgres healthy 后再起；此处再跑迁移兜底。
alembic upgrade head
# exec：用 uvicorn 替换当前 shell，便于 SIGTERM 优雅退出
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
