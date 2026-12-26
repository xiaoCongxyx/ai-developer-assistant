<script setup lang="ts">
import { computed, ref } from 'vue'
import { useChatStore } from '@/stores/chat'
import ConversationItem from './ConversationItem.vue'
import { Plus } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { validateConversationTitle } from '@/utils/conversation'

const chatStore = useChatStore()

/** 侧栏搜索框。只影响本组件的展示，不改 store 里的会话数组 */
const keyword = ref('')

/**
 * 按标题做本地过滤。会话列表已经在 Pinia 里，标题搜索不必再请求后端。
 * keyword 变化时 computed 会自动重算，类似前端对已拿到的表格做 filter。
 */
const filteredConversations = computed(() => {
  const query = keyword.value.trim().toLowerCase()
  if (!query) return chatStore.conversations
  return chatStore.conversations.filter((item) =>
    item.title.toLowerCase().includes(query),
  )
})

const createChat = () => {
  if (chatStore.loading) return
  // 新建后标题是「新对话」，若还留着搜索词，新会话可能被过滤掉，列表上看不见当前项
  keyword.value = ''
  void chatStore.createConversation()
}

const handleSelect = (id: string) => {
  if (chatStore.loading) return
  void chatStore.switchConversation(id)
}

const handleDelete = async (id: string) => {
  if (chatStore.loading) return
  const conversation = chatStore.conversations.find((item) => item.id === id)
  if (!conversation) return

  try {
    await ElMessageBox.confirm(
      `删除后无法恢复「${conversation.title}」。确定要删除吗？`,
      '删除会话',
      {
        confirmButtonText: '确定删除',
        cancelButtonText: '取消',
        type: 'warning',
      },
    )
    await chatStore.deleteConversation(id)
    ElMessage.success('会话已删除')
  } catch (error) {
    // 用户点取消或关闭，不属于异常
    if (error === 'cancel' || error === 'close') return
    console.error(error)
    ElMessage.error('删除失败，请稍后重试')
  }
}

const handleRename = async (id: string) => {
  if (chatStore.loading) return
  const conversation = chatStore.conversations.find((item) => item.id === id)
  if (!conversation) return

  try {
    const { value } = await ElMessageBox.prompt('请输入新的会话标题', '重命名', {
      inputValue: conversation.title,
      confirmButtonText: '保存',
      cancelButtonText: '取消',
      inputValidator: validateConversationTitle,
    })
    const title = value.trim()
    if (!title || title === conversation.title) return
    try {
      await chatStore.updateConversationTitle(conversation.id, title)
      ElMessage.success('标题已更新')
    } catch {
      ElMessage.warning('标题已保存在本地，同步到服务器失败')
    }
  } catch {
    // 用户取消：不弹错误
  }
}
</script>

<template>
  <div class="conversation">
    <!-- 新建对话按钮 -->
    <el-button
      type="primary"
      :icon="Plus"
      class="new-chat"
      :disabled="chatStore.loading"
      @click="createChat"
    >
      新建对话
    </el-button>

    <!-- 分组标题 -->
    <div class="section-title">聊天记录</div>

    <!-- 本地按标题过滤；生成中禁用，避免和会话切换抢状态 -->
    <el-input
      v-model="keyword"
      class="search-input"
      clearable
      placeholder="搜索会话标题"
      :disabled="chatStore.loading"
    />

    <!-- 会话列表：渲染过滤后的结果，store 仍保留完整数组 -->
    <div class="list-wrapper" :class="{ 'is-busy': chatStore.loading }">
      <p
        v-if="keyword.trim() && filteredConversations.length === 0"
        class="empty-search"
      >
        没有匹配的会话
      </p>
      <ConversationItem
        v-for="item in filteredConversations"
        :key="item.id"
        :conversation="item"
        :active="item.id === chatStore.currentConversationId"
        :disabled="chatStore.loading"
        @select="handleSelect(item.id)"
        @delete="handleDelete"
        @rename="handleRename"
      />
    </div>
  </div>
</template>

<style scoped>
.conversation {
  padding: 16px 12px;
  overflow-y: auto;
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

/* 新建对话按钮 */
.new-chat {
  width: 100%;
  height: 40px;
  border-radius: 10px;
  justify-content: center;
  font-weight: 500;
}

/* 分组标题 */
.section-title {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  padding: 8px 12px 4px;
  margin-top: 4px;
}

.search-input {
  width: 100%;
}

.empty-search {
  margin: 8px 12px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

/* 列表容器 */
.list-wrapper {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.list-wrapper.is-busy {
  opacity: 0.85;
}

/* 滚动条适配明暗 */
.conversation::-webkit-scrollbar {
  width: 4px;
}
.conversation::-webkit-scrollbar-thumb {
  background: var(--el-border-color-lighter);
  border-radius: 2px;
}
.conversation::-webkit-scrollbar-track {
  background: transparent;
}
</style>
