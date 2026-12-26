<script setup lang="ts">
import { onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useChatStore } from '@/stores/chat'
import { useKnowledgeBaseStore } from '@/stores/knowledgeBase'
import { Plus } from '@element-plus/icons-vue'
import { validateConversationTitle } from '@/utils/conversation'

const chatStore = useChatStore()
const knowledgeBaseStore = useKnowledgeBaseStore()

const handleNewChat = () => {
  void chatStore.createConversation()
}

async function handleRename() {
  if (chatStore.loading) return
  const current = chatStore.currentConversation
  if (!current) return

  try {
    const { value } = await ElMessageBox.prompt('请输入新的会话标题', '重命名', {
      inputValue: current.title,
      confirmButtonText: '保存',
      cancelButtonText: '取消',
      inputValidator: validateConversationTitle,
    })
    const title = value.trim()
    if (!title || title === current.title) return
    try {
      await chatStore.updateConversationTitle(current.id, title)
      ElMessage.success('标题已更新')
    } catch {
      // 本地已改名，但 PATCH 失败
      ElMessage.warning('标题已保存在本地，同步到服务器失败')
    }
  } catch {
    // 用户取消：不弹错误
  }
}

onMounted(() => {
  knowledgeBaseStore.fetchKnowledgeBases()
})
</script>

<template>
  <div class="chat-header">
    <h2
      class="title"
      :class="{ 'is-disabled': chatStore.loading }"
      :title="chatStore.loading ? '生成中不可改名' : (chatStore.currentConversation?.title || 'AI Chat')"
      @click="handleRename"
    >
      {{ chatStore.currentConversation?.title || 'AI Chat' }}
    </h2>

    <div class="header-actions">
      <!--
        清空后 v-model 变成 null，请求就不带 knowledge_base_id。
        这表示检索全部知识库，不是关闭检索。
      -->
      <el-select
        v-model="knowledgeBaseStore.selectedKnowledgeBaseId"
        clearable
        placeholder="全部知识库"
        style="width: 220px"
        :disabled="chatStore.loading"
      >
        <el-option
          v-for="item in knowledgeBaseStore.knowledgeBases"
          :key="item.id"
          :label="item.name"
          :value="item.id"
        />
      </el-select>

      <el-button
        type="primary"
        :icon="Plus"
        :disabled="chatStore.loading"
        @click="handleNewChat"
      >
        新建对话
      </el-button>
    </div>
  </div>
</template>

<style scoped>
.chat-header {
  height: 60px;
  padding: 0 24px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-bottom: 1px solid var(--el-border-color-lighter);
  background: var(--el-bg-color);
}

.title {
  margin: 0;
  min-width: 0;
  max-width: 46%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 17px;
  font-weight: 600;
  color: var(--el-text-color-primary);
  letter-spacing: 0.3px;
  cursor: pointer;
}
.title.is-disabled {
  cursor: not-allowed;
  opacity: 0.7;
}
.header-actions {
  display: flex;
  align-items: center;
  gap: 12px;
}
</style>
