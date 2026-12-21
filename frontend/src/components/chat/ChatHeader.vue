<script setup lang="ts">
import { onMounted } from 'vue'
import { useChatStore } from '@/stores/chat'
import { useKnowledgeBaseStore } from '@/stores/knowledgeBase'
import { Plus } from '@element-plus/icons-vue'
const chatStore = useChatStore()
const knowledgeBaseStore = useKnowledgeBaseStore()
const handleNewChat = () => {
  void chatStore.createConversation()
}
onMounted(() => {
  knowledgeBaseStore.fetchKnowledgeBases()
})
</script>

<template>
  <template>
    <div class="chat-header">
      <h2 class="title">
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
  font-size: 17px;
  font-weight: 600;
  color: var(--el-text-color-primary);
  letter-spacing: 0.3px;
}
.header-actions {
  display: flex;
  align-items: center;
  gap: 12px;
}
</style>
