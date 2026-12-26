"""
文档处理 Worker：从 Redis 队列 BRPOP 取任务并执行（与 LPUSH 组成 FIFO）。

启动（在 backend 目录、已激活 venv、.env 已配置）：

    python -m app.worker.document_worker
"""

from __future__ import annotations

import asyncio
import json
import logging
import signal
import time

from app.constants.document import DocumentStatus
from app.core.database import SessionLocal
from app.core.job_queue import (
    blocking_dequeue_document_job,
    enqueue_document_dead_letter,
    get_document_worker_id,
    touch_document_worker_heartbeat,
)
from app.core.redis_client import get_redis
from app.models.document import Document
from app.services.document import mark_document_failed
from app.tasks.document_tasks import process_document_task

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("app.worker.document")

_should_stop = False


def _job_log(event: str, **fields: object) -> str:
    """任务链路结构化日志：统一 JSON，调用方只关心 event 与字段。"""
    return json.dumps({"event": event, **fields}, ensure_ascii=False)


def _handle_stop(signum: int, frame: object) -> None:
    global _should_stop
    _should_stop = True
    logger.info("document_worker_stop_requested signal=%s", signum)


def ensure_failed_before_dead_letter(
    document_id: int,
    error_message: str,
) -> dict[str, str | None]:
    """
    入死信前兜底：尽量保证 DB 状态是 failed，运维列表能看到错误文案。

    - 已是 failed：若 error_message 为空则补写
    - 仍是 processing：走 mark_document_failed（PROCESSING → FAILED）
    - 文档不存在或其它状态：只打日志，不阻断死信入队

    返回落库后的 status / error_message，供结构化日志对单。
    面试点：队列里的 id 与 DB 状态要对齐，否则「死信有货、文档仍显示 processing」。

    Python：`dict[str, str | None]` 表示「字符串键 → 值是 str 或 None」
   （前端里像 Record<string, string | null>）。
    """
    with SessionLocal() as db:
        document = db.get(Document, document_id)
        if document is None:
            logger.warning(
                "dead_letter_skip_mark_failed missing document_id=%s",
                document_id,
            )
            return {"final_status": None, "error_message": None}

        if document.status == DocumentStatus.FAILED.value:
            if not (document.error_message or "").strip():
                document.error_message = (error_message or "处理失败")[:200]
                db.commit()
            return {
                "final_status": document.status,
                "error_message": document.error_message or None,
            }

        if document.status == DocumentStatus.PROCESSING.value:
            mark_document_failed(
                db,
                document,
                error_message=error_message or "处理失败，已进入死信",
            )
            return {
                "final_status": document.status,
                "error_message": document.error_message or None,
            }

        logger.warning(
            "dead_letter_unexpected_status document_id=%s status=%s",
            document_id,
            document.status,
        )
        return {
            "final_status": document.status,
            "error_message": document.error_message or None,
        }


async def run_forever() -> None:
    signal.signal(signal.SIGINT, _handle_stop)
    signal.signal(signal.SIGTERM, _handle_stop)

    redis_client = get_redis()
    worker_id = get_document_worker_id()
    logger.info("document_worker_started worker_id=%s", worker_id)
    try:
        while not _should_stop:
            # 每次循环刷新本实例心跳；BRPOP 最长约 5s，TTL 默认 30s 足够覆盖空等。
            await asyncio.to_thread(
                touch_document_worker_heartbeat,
                redis_client,
                worker_id,
            )
            # brpop 在线程里跑，避免阻塞事件循环（redis-py 默认同步客户端）。
            job_id = await asyncio.to_thread(
                blocking_dequeue_document_job,
                redis_client,
                5,
            )
            if job_id is None:
                continue
            logger.info(
                _job_log(
                    "document_job_dequeued",
                    document_id=job_id,
                    worker_id=worker_id,
                )
            )
            started = time.perf_counter()
            try:
                await process_document_task(job_id)
                elapsed_ms = (time.perf_counter() - started) * 1000
                # 与 HTTP access 日志同字段风格，便于以后接日志平台过滤
                logger.info(
                    _job_log(
                        "document_job_succeeded",
                        document_id=job_id,
                        duration_ms=round(elapsed_ms, 1),
                        worker_id=worker_id,
                    )
                )
            except Exception as exc:
                elapsed_ms = (time.perf_counter() - started) * 1000
                # 主队列已弹出；失败写入死信，worker 继续跑。
                # exception 仍打堆栈；message 用 JSON 方便检索。
                logger.exception(
                    _job_log(
                        "document_job_failed",
                        document_id=job_id,
                        duration_ms=round(elapsed_ms, 1),
                        worker_id=worker_id,
                    )
                )
                # 兜底后的 DB 快照；日志用它，避免只看见异常栈却对不上最终状态
                snapshot: dict[str, str | None] = {
                    "final_status": None,
                    "error_message": None,
                }
                try:
                    # task 层多数已标 failed；这里再兜底，避免卡在 processing
                    snapshot = ensure_failed_before_dead_letter(job_id, str(exc))
                except Exception:
                    logger.exception(
                        _job_log(
                            "document_job_mark_failed_before_dead_letter_failed",
                            document_id=job_id,
                            worker_id=worker_id,
                        )
                    )
                try:
                    enqueue_document_dead_letter(redis_client, job_id)
                    # 入死信成功后再打一条：带 final_status，方便 grep document_id 对单
                    logger.info(
                        _job_log(
                            "document_job_dead_letter_enqueued",
                            document_id=job_id,
                            duration_ms=round(elapsed_ms, 1),
                            worker_id=worker_id,
                            final_status=snapshot.get("final_status"),
                            error_message=snapshot.get("error_message"),
                        )
                    )
                except Exception:
                    logger.exception(
                        _job_log(
                            "document_job_dead_letter_failed",
                            document_id=job_id,
                            worker_id=worker_id,
                        )
                    )
    finally:
        redis_client.close()
        logger.info("document_worker_stopped")


if __name__ == "__main__":
    asyncio.run(run_forever())
