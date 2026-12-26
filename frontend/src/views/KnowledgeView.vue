<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import KnowledgeHeader from '@/components/knowledge/KnowledgeHeader.vue'
import KnowledgeList from '@/components/knowledge/KnowledgeList.vue'
import KnowledgeFormDialog from '@/components/knowledge/KnowledgeFormDialog.vue'
import { useKnowledgeBaseStore } from '@/stores/knowledgeBase'
import type { CreateKnowledgeBaseData, UpdateKnowledgeBaseData } from '@/types/knowledgeBase'

const knowledgeBaseStore = useKnowledgeBaseStore()

/** 知识库搜索框。只影响本页展示，不改 store 里的列表 */
const keyword = ref('')

/**
 * 按名称做本地过滤。知识库列表已经在 Pinia 里，不必为搜索再打后端。
 */
const filteredKnowledgeBases = computed(() => {
  const query = keyword.value.trim().toLowerCase()
  if (!query) return knowledgeBaseStore.knowledgeBases
  return knowledgeBaseStore.knowledgeBases.filter((item) =>
    item.name.toLowerCase().includes(query),
  )
})

// 📌 弹窗状态
const dialogVisible = ref(false)

// 📌 当前是否编辑模式
const isEdit = ref(false)

// 📌 当前编辑的知识库 ID
const editingId = ref<number | null>(null)

// 📌 表单初始数据
const formData = reactive({
  name: '',
  description: '',
})

// 📌 页面初始化时获取知识库
const fetchKnowledgeBases = async () => {
  try {
    await knowledgeBaseStore.fetchKnowledgeBases()
  } catch (error) {
    console.error(error)
    ElMessage.error('知识库加载失败')
  }
}

// 创建
const handleCreate = () => {
  isEdit.value = false
  editingId.value = null

  formData.name = ''
  formData.description = ''

  dialogVisible.value = true
}

// 编辑
const handleEdit = (id: number) => {
  const knowledgeBase = knowledgeBaseStore.knowledgeBases.find((v) => v.id === id)

  if (!knowledgeBase) return

  isEdit.value = true
  editingId.value = id

  formData.name = knowledgeBase.name
  formData.description = knowledgeBase.description

  dialogVisible.value = true
}

// 提交
const handleSubmit = async (data: CreateKnowledgeBaseData | UpdateKnowledgeBaseData) => {
  try {
    if (isEdit.value && editingId.value !== null) {
      await knowledgeBaseStore.updateKnowledgeBase(editingId.value, data)

      ElMessage.success('知识库更新成功')
    } else {
      await knowledgeBaseStore.createKnowledgeBase(data)

      ElMessage.success('知识库创建成功')
    }
    dialogVisible.value = false
  } catch (error) {
    console.error(error)
    ElMessage.error('操作失败，请稍后重试')
  }
}

// 删除
const handleDelete = async (id: number) => {
  try {
    await ElMessageBox.confirm('删除后，该知识库将无法继续使用。确定要删除吗？', '删除知识库', {
      confirmButtonText: '确定删除',
      cancelButtonText: '取消',
      type: 'warning',
    })
    await knowledgeBaseStore.deleteKnowledgeBase(id)
    ElMessage.success('删除成功')
  } catch (error) {
    // 用户主动点击取消，不属于异常
    if (error === 'cancel' || error === 'close') {
      return
    }
    console.error(error)
    ElMessage.error('删除失败，请稍后重试')
  }
}

onMounted(() => {
  fetchKnowledgeBases()
})
</script>

<template>
  <div class="knowledge-page">
    <KnowledgeHeader @create="handleCreate" />

    <el-input
      v-model="keyword"
      class="knowledge-search"
      clearable
      placeholder="搜索知识库名称"
    />

    <!-- 搜索无结果时不要走 KnowledgeList 的「暂无知识库」，否则会误以为数据被删了 -->
    <p
      v-if="keyword.trim() && filteredKnowledgeBases.length === 0 && knowledgeBaseStore.knowledgeBases.length > 0"
      class="empty-search"
    >
      没有匹配的知识库
    </p>

    <KnowledgeList
      v-else
      :items="filteredKnowledgeBases"
      :loading="knowledgeBaseStore.loading"
      @edit="handleEdit"
      @delete="handleDelete"
    />

    <KnowledgeFormDialog
      v-model="dialogVisible"
      :is-edit="isEdit"
      :initial-data="formData"
      @submit="handleSubmit"
    />

    <router-view />
  </div>
</template>

<style scoped>
.knowledge-page {
  height: 100%;
  padding: 24px;
  box-sizing: border-box;
  overflow-y: auto;
}

.knowledge-search {
  width: 280px;
  margin-bottom: 16px;
}

.empty-search {
  margin: 0 0 16px;
  font-size: 14px;
  color: var(--el-text-color-secondary);
}
</style>
