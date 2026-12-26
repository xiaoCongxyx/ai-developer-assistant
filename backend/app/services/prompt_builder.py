from app.core.config import settings
from app.schemas.chat import ChatMessage

class PromptBuilder:
    """
    组装第一次发给模型的消息。

    顺序是：系统提示词、历史对话、当前问题。
    检索片段不在这里插入，稍后以 role=tool 写回对话。
    """

    def build_messages(
        self,
        system_prompt: str,
        history: list[ChatMessage],
        query: str,
        history_summary: str | None = None,
    ) -> list[dict[str, str]]:
        """
        组装第一次发给模型的消息。

        这时还没有检索结果。参考资料稍后以 role=tool 写回对话，
        不在这条消息列表里塞一个空的参考资料段。

        历史只保留最近 N 条（CHAT_HISTORY_MAX_MESSAGES），避免撑爆上下文；
        数据库里的完整历史不受影响。面试点：截断是推理窗口策略，不是删数据。

        history_summary：可选；有则用摘要替换静态「已省略」说明，无则回退静态文案。
        """
        messages = [
            {
                "role": "system",
                "content": system_prompt,
            }
        ]
        max_n = settings.CHAT_HISTORY_MAX_MESSAGES
        recent = history[-max_n:] if max_n > 0 else history

        # 发生截断时告知模型，避免它以为这就是全部上下文
        if max_n > 0 and len(history) > max_n:
            summary = (history_summary or "").strip()
            if summary:
                content = f"以下是更早对话的摘要，供参考：\n{summary}"
            else:
                content = (
                    "（更早的对话已省略，仅保留最近若干轮。"
                    "若与更早内容冲突，以用户最新表述为准。）"
                )
            messages.append(
                {
                    "role": "system",
                    "content": content,
                }
            )

        messages.extend(
            {
                "role": item.role,
                "content": item.content,
            }
            for item in recent
        )
        messages.append(
            {
                "role": "user",
                "content": query,
            }
        )
        return messages
