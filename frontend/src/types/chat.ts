export type MessageRole = 'user' | 'assistant'

export interface ReferenceChunk {
  chunk_id: string

  chunk_index: number

  score: number

  content?: string
}
export interface Reference {
  document_name: string

  knowledge_base_name: string

  chunks: ReferenceChunk[]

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

  /** 后端 conversations.id；未同步前为空 */
  serverId?: number

  title: string

  createdAt: string

  updatedAt: string

  messages: Message[]
}