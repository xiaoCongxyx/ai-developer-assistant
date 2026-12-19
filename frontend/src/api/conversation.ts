import request from '@/utils/request'

export type ConversationDto = {
  id: number
  user_id: number
  title: string
  created_at: string
  updated_at: string
}

export const createConversationApi = (title = '新对话') => {
  return request.post<ConversationDto, ConversationDto>('/conversations', { title })
}

export const listConversationsApi = () => {
  return request.get<ConversationDto[], ConversationDto[]>('/conversations')
}

export type MessageDto = {
  id: number
  conversation_id: number
  role: string
  content: string
  created_at: string
}

export const listMessagesApi = (conversationId: number) => {
  return request.get<MessageDto[], MessageDto[]>(
    `/conversations/${conversationId}/messages`,
  )
}

export const deleteConversationApi = (conversationId: number) => {
  return request.delete(`/conversations/${conversationId}`)
}

export const renameConversationApi = (conversationId: number, title: string) => {
  return request.patch<ConversationDto, ConversationDto>(
    `/conversations/${conversationId}`,
    { title },
  )
}
