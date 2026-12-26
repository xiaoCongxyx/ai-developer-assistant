# AI Developer Assistant

一个基于 Vue3 + FastAPI + LLM 的 AI 开发助手。

## Tech Stack

### Frontend
- Vue3
- TypeScript
- Pinia
- Vue Router
- Element Plus

### Backend
- FastAPI
- Python 3.12
- PostgreSQL / Redis / Qdrant（Docker Compose 编排）

### AI
- OpenAI Compatible API

## Features

- Chat
- Code Analysis
- Prompt Optimization
- Project Assistant

## Run

### 一键（Docker Compose）

前置：安装 Docker，并准备 `backend/.env`（可参考 `backend/.env.example`，需包含 LLM 与 `SECRET_KEY` 等）。

在项目根目录：

```bash
docker compose up -d --build
```

| 服务 | 地址 / 说明 |
|---|---|
| 前端 | http://127.0.0.1:8080 |
| API | http://127.0.0.1:8000 |
| 就绪检查 | http://127.0.0.1:8000/ready （queue：pending/dead/worker；积压或 worker stale 不单独 503） |
| document-worker | 消费 Redis 文档队列（无对外端口；healthcheck 查**本实例**心跳 key） |

常用：

```bash
docker compose ps
docker compose logs -f api
docker compose logs -f document-worker
docker compose down
```

### 本机开发（可选）

**Frontend**

```bash
cd frontend
npm install
npm run dev
# 纯函数单测（Vitest；CI 的 frontend-ci 也会跑）
npm test
```

**Backend**

```bash
cd backend
source .venv/bin/activate
uvicorn app.main:app --reload
```

本机跑 API 时，依赖仍可用 Compose 只起中间件：`docker compose up -d postgres redis qdrant`。

**文档处理 Worker（与 API 分开）**

上传/重试只把任务推入 Redis。Compose 一键启动已包含 `document-worker`；本机开发可另开进程：

```bash
cd backend
source .venv/bin/activate
python -m app.worker.document_worker
```

消费失败的 `document_id` 会进入死信队列（默认 key：`document:jobs:dead`），主 worker 继续运行。登录后可调用：

```bash
# 主队列 + 死信积压
curl -s http://127.0.0.1:8000/document-jobs/stats \
  -H "Authorization: Bearer <token>"

# 死信条数 + id 列表（?limit=50）
curl -s "http://127.0.0.1:8000/document-jobs/dead-letter?limit=50" \
  -H "Authorization: Bearer <token>"

# 重放一条到主队列
curl -s -X POST http://127.0.0.1:8000/document-jobs/dead-letter/replay \
  -H "Authorization: Bearer <token>"

# 清理单条幽灵死信项（仅 DB 已无的 id）
curl -s -X DELETE http://127.0.0.1:8000/document-jobs/dead-letter/99 \
  -H "Authorization: Bearer <token>"

# 批量清理幽灵死信项
curl -s -X POST "http://127.0.0.1:8000/document-jobs/dead-letter/purge-missing?limit=50" \
  -H "Authorization: Bearer <token>"
```

`GET /stats` 返回 `pending` / `dead` / `worker` / `worker_count` / `worker_ids`（与 `/ready` 的 queue 同源）。`GET /dead-letter` 返回 `count`、`document_ids` 与带文档摘要的 `items`（幽灵 id 为 `missing: true`）。`POST .../replay` 会先重置文档为 pending，再入主队列；文档不存在或状态不允许时把 id 塞回死信并返回 4xx。`DELETE .../dead-letter/{id}` 与 `POST .../purge-missing` 仅清理 DB 已不存在的幽灵 id。

**排障：本机启 API 报无法连接数据库**

`backend/.env` 若使用 Postgres（`postgresql+psycopg2://...@localhost:5432/...`），必须先起数据库：

```bash
docker compose up -d postgres
```

确认 Docker Desktop 已运行，且 `docker compose ps` 里 postgres 为 healthy。启动失败时终端也会提示上述命令。

## CI

推送或 PR 到 `dev` / `main` 时，GitHub Actions 会跑：

| Workflow | 做什么 |
|---|---|
| `frontend-ci` | `frontend` 下 `npm ci` + `type-check` + `npm test` + `build-only` |
| `backend-ci` | 安装 `requirements.txt`，跑可离线单测（与 workflow 列表一致：tool / rate_limit / job_queue / conversation / settings 校验等） |

本地等价命令：

```bash
cd frontend && npm ci && npm run type-check && npm test && npm run build-only

cd backend
source .venv/bin/activate
# 需具备 Settings 所需环境变量（或已有 .env）
# 用例列表与 .github/workflows/backend-ci.yml 中 Unit tests 保持一致
python -m unittest \
  tests.test_tool_calling \
  tests.test_search_scope \
  tests.test_login_rate_limit \
  tests.test_chat_rate_limit \
  tests.test_job_queue \
  -v
```
