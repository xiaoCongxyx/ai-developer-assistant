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
    ) -> list[dict[str, str]]:
        """
        组装第一次发给模型的消息。

        这时还没有检索结果。参考资料稍后以 role=tool 写回对话，
        不在这条消息列表里塞一个空的参考资料段。
        """
        messages = [
            {
                "role": "system",
                "content": system_prompt,
            }
        ]
        messages.extend(
            {
                "role": item.role,
                "content": item.content,
            }
            for item in history
        )
        messages.append(
            {
                "role": "user",
                "content": query,
            }
        )
        return messages
