<script setup lang="ts">
import { onMounted } from 'vue'

import ChatHeader from '@/components/chat/ChatHeader.vue'
import ChatInput from '@/components/chat/ChatInput.vue'
import ChatWindow from '@/components/chat/ChatWindow.vue'

import { useChatStore } from '@/stores/chat'
import { usePublicSettingsStore } from '@/stores/publicSettings'
import { createMessage } from '@/utils/chat'

import { ElMessage } from 'element-plus'

import { streamChatMessage } from '@/api/chat'
import { NO_KB_REFERENCES_WARNING } from '@/constants/chat'
import { isRequestAborted } from '@/utils/abort'
import { formatFetchApiError } from '@/utils/apiError'
import { generateTitle, isDefaultConversationTitle } from '@/utils/conversation'
import type { Reference } from '@/types/chat'

import { useKnowledgeBaseStore } from '@/stores/knowledgeBase'

const chatStore = useChatStore()
const knowledgeBaseStore = useKnowledgeBaseStore()
const publicSettingsStore = usePublicSettingsStore()

onMounted(() => {
  // 与 Settings 共用一次公开配置；失败时 store 回落本地常量
  void publicSettingsStore.loadOnce()
})

// 终止请求
let abortController: AbortController | null = null

/** 流式 [REFERENCES] 里单条原始引用（按文档分组之前的扁平结构） */
interface StreamRawReference {
  chunk_id: number
  chunk_index?: number
  score: number
  content?: string
  document_name?: string
  knowledge_base_name?: string | null
}

// 停止生成handle
const stopGenerating = () => {
  abortController?.abort()
}

// 抽离AI接口调用逻辑  负责公共的 AI 生成流程。
const generateAIResponse = async (content: string, loadingIndex?: number) => {
  chatStore.setLoading(true)

  try {
    if (loadingIndex === undefined) {
      chatStore.addLoadingMessage()
    } else {
      chatStore.addLoadingMessage(loadingIndex)
    }

    abortController = new AbortController()

    // 当前消息已经加入 Pinia，因此需要排除最后一条消息。
    // 最后一条就是用户刚刚发送的问题。
    // 排除 loading 与欢迎语：欢迎语只服务 UI，不进模型上下文、不占窗口额度
    const allHistory =
      chatStore.currentConversation?.messages
        .filter((v) => !v.loading && !v.isWelcome)
        .slice(0, -1)
        .map((v) => ({
          role: v.role as 'user' | 'assistant',
          content: v.content,
        })) ?? []
    // 优先用公开配置下发的窗口；落库/侧边栏仍用完整本地消息
    const history = allHistory.slice(-publicSettingsStore.historyMaxMessages)

    // 流式请求返回结果
    let buffer = ''
    let referencesParsed = false
    // 本轮是否拿到非空引用（用于知识库已选但无引用时的诚实提示）
    let gotReferences = false

    const conversationId = await chatStore.ensureServerConversation()

    await streamChatMessage(
      {
        message: content,
        history,
        // 只在用户选了知识库时才带上 ID。
        // JSON.stringify 会丢掉 undefined，所以未选择时请求体里没有这个字段。
        knowledge_base_id: knowledgeBaseStore.selectedKnowledgeBaseId ?? undefined,
        conversation_id: conversationId,
      },
      (chunk) => {
        buffer += chunk

        // 还没解析引用时，尝试查找标记
        if (!referencesParsed) {
          const refEnd = buffer.indexOf('[ANSWER]')

          if (refEnd !== -1) {
            // 提取引用部分
            const refPart = buffer.slice(0, refEnd)
            const refMatch = refPart.match(/\[REFERENCES\](.+)/)

            if (refMatch && refMatch[1]) {
              try {
                const rawReferences = JSON.parse(refMatch[1]) as StreamRawReference[]

                // 1. 过滤掉没有知识库名称的引用（避免历史脏数据）
                const filtered = rawReferences.filter(
                  (ref) => ref.knowledge_base_name != null,
                )

                // 按 chunk_id 去重（同一个片段只保留一条）
                const seen = new Set<number>()
                const uniqueReferences = filtered.filter((ref) => {
                  if (seen.has(ref.chunk_id)) return false
                  seen.add(ref.chunk_id)
                  return true
                })

                // 3. 按相似度降序排序，展示条数跟公开配置 Top-K 对齐
                const sorted = uniqueReferences.sort((a, b) => b.score - a.score)
                const topRefs = sorted.slice(0, publicSettingsStore.retrievalTopK)

                // 把引用存到当前正在生成的消息上
                const conversation = chatStore.currentConversation
                const message = conversation?.messages.find(
                  (v) => v.id === chatStore.streamingMessageId,
                )

                // 按文档名称分组聚合引用
                // 目的：同一文档的多个片段合并展示，避免重复出现
                const groupedReferences: Reference[] = Object.values(
                  topRefs.reduce<Record<string, Reference>>((acc, ref) => {
                    const docName = ref.document_name || '未知文档'

                    if (!acc[docName]) {
                      acc[docName] = {
                        document_name: docName,
                        knowledge_base_name: ref.knowledge_base_name ?? '',
                        chunks: [],
                      }
                    }

                    acc[docName].chunks.push({
                      chunk_id: String(ref.chunk_id),
                      chunk_index: ref.chunk_index ?? 0,
                      score: ref.score,
                      content: ref.content,
                    })

                    return acc
                  }, {}),
                )

                // 如果消息存在，并且没有引用，则将引用存到消息上
                if (message && !message.references) {
                  message.references = groupedReferences
                }
                if (groupedReferences.length > 0) {
                  gotReferences = true
                }
              } catch (e) {
                console.error('解析引用失败', e)
              }
            }
            // 引用之后的内容才是回答
            buffer = buffer.slice(refEnd + '[ANSWER]'.length)
            referencesParsed = true
          }
        }

        // 如果已经解析了引用，或者根本没有引用标记（普通回答），就追加内容
        if (referencesParsed || !buffer.includes('[REFERENCES]')) {
          // 没有引用标记，就是普通回答
          if (buffer.trim()) {
            // 如果内容不为空，则追加内容
            chatStore.appendStreamingMessage(buffer)
            buffer = '' // 清空缓冲区，避免重复追加
          }
        }
      },
      abortController.signal,
    )

    // 选了知识库却没有引用：可能是未命中，也可能是检索侧故障
    if (knowledgeBaseStore.selectedKnowledgeBaseId != null && !gotReferences) {
      ElMessage.warning(NO_KB_REFERENCES_WARNING)
    }

    // 完成流式请求后要设置loading状态
    chatStore.finishStreamingMessage()
  } catch (error) {
    // 用户主动停止：取消不当成接口异常。
    // 若还没流出任何字，删掉空气泡；否则收尾 loading，保留已生成内容。
    if (isRequestAborted(error)) {
      const streamingId = chatStore.streamingMessageId
      const streamingMsg = streamingId
        ? chatStore.currentConversation?.messages.find((m) => m.id === streamingId)
        : undefined
      if (streamingMsg && !streamingMsg.content.trim()) {
        chatStore.removeMessage(streamingMsg.id)
      } else {
        chatStore.finishStreamingMessage()
      }
      return
    }

    console.error(error)

    // 与 axios 页同一套文案契约；用户取消已在上方 return
    const message = formatFetchApiError(error, '服务器连接失败，请稍后重试。')
    const status = (error as { status?: number })?.status

    chatStore.replaceLoadingMessage(message)
    if (status === 429) {
      ElMessage.warning(message)
    }
  } finally {
    chatStore.setLoading(false)
    abortController = null
  }
}

// 重新生成
const handleRegenerate = async (id: string) => {
  if (chatStore.loading) return

  const conversation = chatStore.currentConversation

  if (!conversation) return

  const index = conversation.messages.findIndex((v) => v.id === id)

  if (index === -1) return

  const userMessage = chatStore.getPreviousUserMessage(id)

  if (!userMessage) return

  // 删除旧的AI回复
  chatStore.removeMessage(id)

  // 在旧 AI 消息的位置重新生成
  await generateAIResponse(userMessage.content, index)
}

const handleSend = async (content: string) => {
  if (!content.trim()) return
  // 防止重复发送
  if (chatStore.loading) return

  // ⭐ 第一条消息生成标题
  const conversation = chatStore.currentConversation

  if (
    conversation &&
    isDefaultConversationTitle(conversation.title) &&
    conversation.messages.length === 1
  ) {
    void chatStore.updateConversationTitle(generateTitle(content))
  }

  // 把客户的问题push到消息列表中去
  chatStore.addMessage(createMessage('user', content))

  await generateAIResponse(content)
}
</script>

<template>
  <div class="chat-page">
    <ChatHeader />

    <ChatWindow @regenerate="handleRegenerate" />

    <ChatInput :loading="chatStore.loading" @send="handleSend" @stop="stopGenerating" />
  </div>
</template>

<style scoped>
.chat-page {
  height: 100%;

  display: flex;
  flex-direction: column;

  overflow: hidden;

  background: var(--bg-page);
}
</style>
