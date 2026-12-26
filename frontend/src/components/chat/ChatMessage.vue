<script setup lang="ts">
import type { Message } from '@/types/chat'
import { useChatStore } from '@/stores/chat'
import md from '@/utils/markdown'
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'

const msgProps = defineProps<{
  message: Message
}>()

const emit = defineEmits<{
  regenerate: []
}>()

const chatStore = useChatStore()

// 渲染消息内容
const htmlContent = computed(() => {
  return md.render(msgProps.message.content)
})

// 展开的文档
const expandedDoc = ref<string | null>(null)

// 切换文档展开状态
const toggleDoc = (docName: string) => {
  // 如果当前文档是展开的，则折叠，否则展开
  expandedDoc.value = expandedDoc.value === docName ? null : docName
}

// 复制消息：成功/失败都给页面反馈，避免用户不知道有没有复制上
const copyMessage = async () => {
  try {
    await navigator.clipboard.writeText(msgProps.message.content)
    ElMessage.success('已复制到剪贴板')
  } catch (error) {
    console.error('复制失败', error)
    ElMessage.error('复制失败，请检查浏览器剪贴板权限')
  }
}

// 重新生成消息
const handleRegenerate = () => {
  if (chatStore.loading) return
  emit('regenerate')
}

const isUser = computed(() => msgProps.message.role === 'user')
</script>

<template>
  <div class="message" :class="msgProps.message.role">
    <div class="message-wrapper">
      <div class="bubble markdown-body">
        <div v-if="msgProps.message.loading && !msgProps.message.content" class="thinking">
          AI 正在思考...
        </div>
        <div v-else v-html="htmlContent"></div>
      </div>

      <!-- 引用来源 -->
      <!-- 引用来源（按文档分组） -->
      <div v-if="message.references && message.references.length > 0" class="references">
        <div class="references-title">参考来源</div>

        <div
          v-for="(docRef, docIndex) in message.references"
          :key="docRef.document_name"
          class="reference-doc"
        >
          <!-- 文档标题 -->
          <div class="reference-header" @click="toggleDoc(docRef.document_name)">
            <span class="ref-index">[{{ docIndex + 1 }}]</span>
            <span class="ref-name">{{ docRef.document_name }}</span>
            <span class="ref-meta">
              {{ docRef.knowledge_base_name }} · {{ docRef?.chunks?.length }} 个片段
            </span>
          </div>

          <!-- 展开后显示该文档下的所有片段 -->
          <div v-if="expandedDoc === docRef.document_name" class="reference-chunks">
            <div v-for="chunk in docRef.chunks" :key="chunk.chunk_id" class="reference-chunk">
              <div class="chunk-meta">
                片段 {{ chunk.chunk_index }} · 相似度 {{ (chunk.score * 100).toFixed(1) }}%
                <span v-if="chunk.score < 0.6" class="ref-low-score">（参考）</span>
              </div>
              <div v-if="chunk.content" class="chunk-content">
                {{ chunk.content }}
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- AI 消息操作区 -->
      <div
        v-if="
          msgProps.message.role === 'assistant' &&
          msgProps.message.content &&
          !msgProps.message.loading &&
          !msgProps.message.isWelcome
        "
        class="message-actions"
      >
        <el-button text size="small" @click="copyMessage">复制</el-button>
        <el-button
          text
          size="small"
          type="primary"
          :disabled="chatStore.loading"
          @click="handleRegenerate"
        >
          重新生成
        </el-button>
      </div>

      <!-- 用户消息：只提供复制，不重新生成 -->
      <div
        v-if="msgProps.message.role === 'user' && msgProps.message.content"
        class="message-actions message-actions--user"
      >
        <el-button text size="small" @click="copyMessage">复制</el-button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.message {
  display: flex;
  margin-bottom: 20px;
}

.message.user {
  justify-content: flex-end;
}

.message.assistant {
  justify-content: flex-start;
}

.message-wrapper {
  max-width: 72%;
  display: flex;
  flex-direction: column;
}

.references {
  margin-top: 12px;
  padding: 10px 12px;
  background: var(--el-fill-color-light);
  border-radius: 8px;
  font-size: 13px;
}

.references-title {
  font-weight: 500;
  margin-bottom: 6px;
  color: var(--el-text-color-regular);
}

.reference-item {
  cursor: pointer;
  padding: 6px 0;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.reference-item:last-child {
  border-bottom: none;
}

.ref-low-score {
  color: var(--el-color-warning);
  font-size: 12px;
}

.reference-content {
  margin-top: 8px;
  padding: 8px 12px;
  background: var(--el-bg-color);
  border-radius: 6px;
  font-size: 13px;
  line-height: 1.6;
  color: var(--el-text-color-regular);
  white-space: pre-wrap;
}

.ref-index {
  color: var(--el-color-primary);
  font-weight: 500;
}

.ref-name {
  flex: 1;
  color: var(--el-text-color-primary);
}

.ref-meta {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

/* 消息气泡 */
.bubble {
  padding: 14px 18px;
  border-radius: 14px;
  line-height: 1.7;
  word-break: break-word;
  transition: all 0.2s ease;
}

/* 用户消息 */
.user .bubble {
  background: var(--el-color-primary);
  color: #ffffff;
  border-bottom-right-radius: 6px;
}

/* AI 消息 */
.assistant .bubble {
  background: var(--el-bg-color);
  color: var(--el-text-color-primary);
  border: 1px solid var(--el-border-color-light);
  border-bottom-left-radius: 6px;
}

/* 思考中 */
.thinking {
  color: var(--el-text-color-secondary);
  font-style: italic;
}

/* 操作按钮区 */
.message-actions {
  display: flex;
  gap: 4px;
  margin-top: 6px;
  padding-left: 8px;
}

.message-actions--user {
  justify-content: flex-end;
  padding-left: 0;
  padding-right: 8px;
}

/* Markdown 内容适配 */
.bubble :deep(p) {
  margin: 0 0 8px;
}
.bubble :deep(p:last-child) {
  margin-bottom: 0;
}
.bubble :deep(pre) {
  margin: 10px 0;
  border-radius: 8px;
}
</style>
