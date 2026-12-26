import type { Message, Conversation } from "@/types/chat";
import {
  createConversationApi,
  deleteConversationApi,
  listConversationsApi,
  listMessagesApi,
  renameConversationApi,
} from "@/api/conversation";
import { createMessage } from "@/utils/chat";
import { sortConversationsByUpdatedAtDesc } from "@/utils/conversation";
import { defineStore } from "pinia";
import { ref, computed, watch } from "vue";

import { saveChatStorage, loadChatStorage, clearChatStorage } from "@/services/chatStorage";



export const useChatStore = defineStore('chat', () => {

  /**
   * 我把请求状态和消息状态分开管理。loading 表示当前是否存在进行中的 AI 请求，streamingMessageId 用于定位具体正在生成的消息。这样不仅支持普通发送，也能支持历史消息重新生成，避免依赖消息数组最后一项。
   */

  // AI是否在处理请求loading
  const loading = ref(false)

  // 当前正在流式生成的消息 ID
  const streamingMessageId = ref<string | null>(null)

  /** 当前流式请求的取消控制器；logout / 停止生成时 abort */
  let streamAbortController: AbortController | null = null

  const beginStreamAbort = () => {
    streamAbortController?.abort()
    streamAbortController = new AbortController()
    return streamAbortController
  }

  const stopStreaming = () => {
    streamAbortController?.abort()
  }

  const clearStreamAbort = () => {
    streamAbortController = null
  }

  // 所有会话
  const conversations = ref<Conversation[]>([])

  /**
   * 把刚更新的会话挪到列表最前。
   * 已经在第一位就不动，避免流式输出时反复改数组。
   * 删除当前会话时用 conversations[0] 选下一条，所以 store 顺序要和「最近更新在前」一致。
   */
  const bumpConversationToFront = (conversationId: string) => {
    const index = conversations.value.findIndex((item) => item.id === conversationId)
    if (index <= 0) return
    const [conversation] = conversations.value.splice(index, 1)
    if (!conversation) return
    conversations.value.unshift(conversation)
  }

  // 当前会话
  const currentConversationId = ref('')

  // 当前会话对象
  const currentConversation = computed(() => conversations.value.find(conversation => conversation.id === currentConversationId.value))

  // 初始化：本地有数据用本地；本地空则尝试拉后端列表（未登录/失败则新建）
  const initConversation = async () => {
    const data = loadChatStorage()

    if (!data || data.conversations.length === 0) {
      try {
        const remoteList = await listConversationsApi()
        if (remoteList.length > 0) {
          const now = new Date().toISOString()
          conversations.value = remoteList.map((remote) => ({
            id: crypto.randomUUID(),
            serverId: remote.id,
            title: remote.title,
            createdAt: remote.created_at || now,
            updatedAt: remote.updated_at || now,
            messages: [
              createMessage('assistant', '欢迎使用 AI Developer Assistant', {
                isWelcome: true,
              }),
            ],
          }))
          const firstId = conversations.value[0]!.id
          currentConversationId.value = firstId
          // 立刻灌当前会话历史，避免还要再点一次切换
          await switchConversation(firstId)
          return
        }
      } catch (error) {
        console.error('拉取后端会话列表失败，将创建本地会话', error)
      }
      void createConversation()
      return
    }

    // 旧缓存可能还是创建顺序；恢复时对齐成最近更新在前
    conversations.value = sortConversationsByUpdatedAtDesc(data.conversations)

    const currentExists = conversations.value.some(
      (item) => item.id === data.currentConversationId,
    )

    if (currentExists) {
      currentConversationId.value = data.currentConversationId
    } else {
      const firstConversation = conversations.value[0]
      if (firstConversation) {
        currentConversationId.value = firstConversation.id
      }
    }

    // 与后端会话列表对账：清掉库里已不存在的 serverId，避免刷新时 GET messages 404 刷屏
    try {
      const remoteList = await listConversationsApi()
      const remoteIds = new Set(remoteList.map((item) => item.id))
      for (const conv of conversations.value) {
        if (conv.serverId != null && !remoteIds.has(conv.serverId)) {
          delete conv.serverId
        }
      }
    } catch {
      // 未登录或列表失败：跳过对账，仍可本地聊
    }

    // 本地有缓存也要对「当前会话」再灌一次后端历史（有 serverId 才拉）
    // 面试点：localStorage 是缓存，服务端是权威；冷启动对齐当前会话即可，其它仍懒加载
    const currentId = currentConversationId.value
    if (currentId) {
      const current = conversations.value.find((item) => item.id === currentId)
      if (current?.serverId) {
        await switchConversation(currentId)
      }
    }
  }

  // watch监听自动保存  
  watch([conversations, currentConversationId], () => {
    saveChatStorage({
      conversations: conversations.value,
      currentConversationId: currentConversationId.value
    })
  },{deep: true})
  

  // 创建会话：本地 UUID 管 UI；异步同步后端拿到 serverId 供落库
  // 默认标题与后端契约统一为「新对话」（旧本地「新聊天」仍由 isDefaultConversationTitle 兼容）
  const createConversation = async (title = '新对话') => {
    const now = new Date().toISOString()

    const conversation: Conversation = {
      id: crypto.randomUUID(),
      title,
      createdAt: now,
      updatedAt: now,
      messages: [
        createMessage('assistant','欢迎使用 AI Developer Assistant', { isWelcome: true })
      ]
    }

    try {
      const remote = await createConversationApi(title)
      conversation.serverId = remote.id
    } catch (error) {
      console.error('同步后端会话失败，仍可本地聊天', error)
    }

    conversations.value.unshift(conversation)

    currentConversationId.value = conversation.id

    return conversation
  }

  /** 当前会话若还没有 serverId，补建后端会话（兼容旧本地数据） */
  const ensureServerConversation = async (): Promise<number | undefined> => {
    const conversation = currentConversation.value
    if (!conversation) return undefined
    if (conversation.serverId) return conversation.serverId
    try {
      const remote = await createConversationApi(conversation.title)
      conversation.serverId = remote.id
      return remote.id
    } catch (error) {
      console.error('补同步后端会话失败', error)
      return undefined
    }
  }

  // 切换会话：有 serverId 时从后端灌历史（失败则沿用本地）
  const switchConversation = async (conversationId: string) => {
    const conversation = conversations.value.find((item) => item.id === conversationId)

    if (!conversation) return

    currentConversationId.value = conversation.id

    if (!conversation.serverId) return

    try {
      const remoteMessages = await listMessagesApi(conversation.serverId)
      const mapped = remoteMessages
        .filter((m) => m.role === 'user' || m.role === 'assistant')
        .map((m) =>
          createMessage(m.role === 'assistant' ? 'assistant' : 'user', m.content, {
            createdAt: m.created_at,
          }),
        )
      conversation.messages =
        mapped.length > 0
          ? mapped
          : [
              createMessage('assistant', '欢迎使用 AI Developer Assistant', {
                isWelcome: true,
              }),
            ]
    } catch (error) {
      const status = (error as { response?: { status?: number } })?.response?.status
      // 会话已删/越权映射 404：清掉脏 serverId，下次 ensure 时重建，避免反复 404
      if (status === 404) {
        delete conversation.serverId
        console.warn('后端会话不存在或无权访问，已清除本地 serverId，沿用本地消息')
        return
      }
      console.error('拉取会话历史失败，沿用本地消息', error)
    }
  }

  // 删除会话：有 serverId 时先删后端（失败仍删本地，避免卡死 UI）
  const deleteConversation = async (conversationId: string) => {
    const target = conversations.value.find((item) => item.id === conversationId)
    if (target?.serverId) {
      try {
        await deleteConversationApi(target.serverId)
      } catch (error) {
        console.error('删除后端会话失败，仍移除本地', error)
      }
    }

    conversations.value = conversations.value.filter(
      (item) => item.id !== conversationId,
    )

    if (currentConversationId.value === conversationId) {
      // 删除最后一条会话的时候需要自动创建新对话
      const nextConversation = conversations.value[0]
      if (nextConversation) {
        // 只改 id 不会拉后端历史；和侧栏点击一样走 switchConversation
        await switchConversation(nextConversation.id)
      } else {
        void createConversation()
      }
    }
  }

  /**
   * 按本地会话 id 改标题。
   * 面试点：列表里的每一项都有自己的 id，不能默认改 currentConversation；
   * 否则以后侧栏改名会改到当前打开的那条。
   */
  const updateConversationTitle = async (conversationId: string, title: string) => {
    const conversation = conversations.value.find((item) => item.id === conversationId)

    if (!conversation) return

    conversation.title = title
    conversation.updatedAt = new Date().toISOString()
    bumpConversationToFront(conversation.id)

    if (!conversation.serverId) return
    try {
      await renameConversationApi(conversation.serverId, title)
    } catch (error) {
      console.error('同步会话标题失败', error)
      // 本地标题已改；把失败抛给页面，由 UI 提示未同步到服务器
      throw error
    }
  }

  // 消息列表增加消息
  const addMessage = (message: Message) => {
    const conversation = currentConversation.value
    if(!conversation) return

    conversation.messages.push(message)
    conversation.updatedAt = new Date().toISOString()
    bumpConversationToFront(conversation.id)
  }

  // 插入消息
  const insertMessage = (index: number, message: Message) => {
    const conversation = currentConversation.value
    if(!conversation) return;
    conversation.messages.splice(index, 0, message)
    conversation.updatedAt = new Date().toISOString()
    bumpConversationToFront(conversation.id)
  }

  // 移除消息 
  const removeMessage = (messageId: string) => {
    const conversation = currentConversation.value
    if(!conversation) return;

    conversation.messages = conversation.messages.filter(v => {
      return v.id !== messageId
    })

    // 如果正在生成的消息被删除，我们应该同步清理
    if (streamingMessageId.value === messageId) {
      streamingMessageId.value = null
    }

    conversation.updatedAt = new Date().toISOString()
    bumpConversationToFront(conversation.id)

  }

  // 获取上一条用户消息
  const getPreviousUserMessage = (messageId: string) => {
    const conversation = currentConversation.value
    if(!conversation) return

    const index = conversation.messages.findIndex(v => v.id === messageId)

    if(index <= 0) return null

    for(let i = index -1; i >= 0; i--) {
      const message = conversation.messages[i]

      if(message?.role === 'user') {
        return message
      }
    }

    return null

  }

  // 追加流式消息内容
  const appendStreamingMessage = (content: string) => {
    const conversation = currentConversation.value
    if(!conversation) return;

    if(!streamingMessageId.value) return

    // 拿到消息列表最后一条消息
    const message = conversation.messages.find(v => v.id === streamingMessageId.value)

    if(!message?.loading) return

    message.content += content

    conversation.updatedAt = new Date().toISOString()
    bumpConversationToFront(conversation.id)

  }

  // 流式请求完成 
  const finishStreamingMessage = () => {
    const conversation = currentConversation.value

    if(!conversation) return

    if(!streamingMessageId.value) return

    const message = conversation.messages.find(v => (v.id === streamingMessageId.value))

    if(!message?.loading) return

    message.loading = false

    conversation.updatedAt = new Date().toISOString()
    bumpConversationToFront(conversation.id)

    // 表示当前没有正在生成的消息
    streamingMessageId.value = null

  }

  // 清空会话消息
  const clearMessages = () => {
    const conversation = currentConversation.value
    if(!conversation) return

    conversation.messages=[
      createMessage(
       'assistant',
       '欢迎使用 AI Developer Assistant',
       {
        isWelcome: true
       }
      )
    ]
    conversation.updatedAt = new Date().toISOString()
    bumpConversationToFront(conversation.id)
  }

  // 设置loading状态
  const setLoading = (state: boolean) => {
    loading.value = state
  }

  // loading时的消息提示 1.默认是插入到消息末尾 => loading切换成AI回答的情况 2.在指定位置插入 重新生成的情况
  const addLoadingMessage = (index?: number) => {

    const message = createMessage('assistant', '', { loading: true })

    if(index === undefined) {
      addMessage(message)
    } else {
      insertMessage(index, message)
    }

    streamingMessageId.value = message.id

  }

  // 替换loading消息提示
  const replaceLoadingMessage = (content: string) => {
    const conversation = currentConversation.value
    if(!conversation) return
    if(!streamingMessageId.value) return

   
    const message = conversation.messages.find(v => v.id === streamingMessageId.value)

    if(!message?.loading) return

    message.loading = false
    message.content = content

    conversation.updatedAt = new Date().toISOString()
    bumpConversationToFront(conversation.id)

    streamingMessageId.value = null
  }


  /**
   * 退出登录 / 会话失效：清本地缓存与内存。
   * 面试点：localStorage 是缓存；不清的话换账号同浏览器会串会话，且 watch 会把旧内存再写回盘。
   */
  const resetLocalSession = () => {
    streamAbortController?.abort()
    streamAbortController = null
    loading.value = false
    streamingMessageId.value = null
    conversations.value = []
    currentConversationId.value = ''
    clearChatStorage()
  }

  return {
    loading,
    conversations,
    currentConversation,
    currentConversationId,
    streamingMessageId,
    beginStreamAbort,
    stopStreaming,
    clearStreamAbort,
    initConversation,
    createConversation,
    ensureServerConversation,
    switchConversation,
    deleteConversation,
    updateConversationTitle,
    getPreviousUserMessage,
    addMessage,
    insertMessage,
    removeMessage,
    clearMessages,
    setLoading,
    addLoadingMessage,
    replaceLoadingMessage,
    appendStreamingMessage,
    finishStreamingMessage,
    resetLocalSession,
  }

})