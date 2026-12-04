export type MessageRole = 'user' | 'assistant'

export interface Reference {
  chunk_id: string

  document_name: string

  knowledge_base_name: string

  chunk_index: number

  score: number
}
export interface Message {
  id: string

  role: MessageRole

  content: string

  createdAt: string 

  loading?: boolean

  isWelcome?: boolean

  references?: Reference[]
}

export interface Conversation {
  id: string

  title: string

  createdAt: string

  updatedAt: string

  messages: Message[]
}