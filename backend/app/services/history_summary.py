"""把被截断的早期历史压成短摘要，供拼 prompt 使用。"""

import logging

from app.providers.llm import chat
from app.schemas.chat import ChatMessage

logger = logging.getLogger(__name__)

_SUMMARY_SYSTEM = (
    "你是对话摘要助手。根据给定的早期对话，用中文写一段不超过 120 字的摘要，"
    "只保留对后续回答有用的约定、事实与未完成事项。不要开场白，不要列表符号。"
)


async def summarize_omitted_history(omitted: list[ChatMessage]) -> str:
    """
    对被截断的消息做一次短摘要。

    空列表返回空串；失败时返回空串，由调用方回退到静态「已省略」说明。
    面试点：摘要是额外一次模型调用，要可降级，不能拖垮主聊天。
    """
    if not omitted:
        return ""

    lines = [f"{m.role}: {m.content}" for m in omitted]
    messages = [
        {"role": "system", "content": _SUMMARY_SYSTEM},
        {"role": "user", "content": "\n".join(lines)},
    ]
    try:
        text = (await chat(messages)).strip()
        return text
    except Exception:
        logger.exception("summarize_omitted_history_failed")
        return ""
