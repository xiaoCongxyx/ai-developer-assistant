<script setup lang="ts">
import { useDocumentStore } from '@/stores/document'
import { useKnowledgeBaseStore } from '@/stores/knowledgeBase'
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import DocumentHeader from '@/components/document/DocumentHeader.vue'
import DocumentList from '@/components/document/DocumentList.vue'
import DocumentUploadDialog from '@/components/document/DocumentUploadDialog.vue'
import { isRequestAborted } from '@/utils/abort'
import {
  documentReprocessLabel,
  documentReprocessSuccessMessage,
} from '@/utils/document'

const knowledgeBaseStore = useKnowledgeBaseStore()
const documentStore = useDocumentStore()
const route = useRoute()
const router = useRouter()

/** 文档搜索框。只影响本页展示，不改 store 里的列表，也不影响处理状态轮询 */
const keyword = ref('')

/**
 * 按文件名做本地过滤。文档已经在 Pinia 里，不必为搜索再打后端。
 */
const filteredDocuments = computed(() => {
  const query = keyword.value.trim().toLowerCase()
  if (!query) return documentStore.documents
  return documentStore.documents.filter((item) =>
    item.name.toLowerCase().includes(query),
  )
})

const uploadDialogVisible = ref(false)
const uploading = ref(false)
/** HTTP 上传发送进度 0~100；仅传输阶段，索引仍靠轮询 status。 */
const uploadPercent = ref(0)
/** 上传进行中的取消控制器；弹窗「停止上传」时 abort。 */
let uploadAbortController: AbortController | null = null
/** 页面正在卸载：abort 仍要发，但不弹「已取消上传」 */
let uploadLeaving = false
const initializing = ref(false) // 页面初始化加载状态

const stopUpload = () => {
  uploadAbortController?.abort()
}

// 文档处理状态轮询定时器
// 📌 必懂：保存定时器 ID，后续才能停止轮询。
const pollingTimer = ref<ReturnType<typeof setInterval> | null>(null)
// 防止重复启动轮询
const polling = ref(false)
// 轮询间隔：3 秒
const POLLING_INTERVAL = 3000

// 从 URL 获取知识库ID
const knowledgeBaseId = computed(() => {
  const val = Number(route.params.id)
  return val
})

// 当前知识库详情
const knowledgeBase = computed(() =>
  knowledgeBaseStore.knowledgeBases.find((item) => item.id === knowledgeBaseId.value),
)

/**
 * 停止文档处理状态轮询
 * 统一清理轮询定时器，防止内存泄漏
 * 所有停止逻辑统一调用这个方法，避免遗漏清理定时器。
 */
const stopPolling = () => {
  if (pollingTimer.value !== null) {
    clearInterval(pollingTimer.value)
    pollingTimer.value = null
  }
  polling.value = false
}

/**
 * 启动轮询：仅在有处理中任务时运行
 * 开始轮询文档处理状态
 * 上传接口成功只代表文件已上传，
 * 不代表文档已经完成解析、分块、向量化和入库。
 * 这是典型的异步任务状态同步场景。
 */
const startPolling = () => {
  // 知识库 ID 无效时，不启动轮询
  if (!knowledgeBaseId.value) {
    return
  }

  // 已经在轮询时，不重复创建定时器
  if (polling.value) {
    return
  }

  // 没有待处理文档时，不需要轮询
  if (!documentStore.hasProcessingDocuments()) {
    return
  }

  polling.value = true

  pollingTimer.value = setInterval(async () => {
    try {
      // 路由发生变化后，不再继续请求旧知识库
      if (!knowledgeBaseId.value) {
        stopPolling()
        return
      }

      await documentStore.fetchDocuments(knowledgeBaseId.value)

      // 当前知识库中的任务全部结束
      if (!documentStore.hasProcessingDocuments()) {
        stopPolling()
      }
    } catch (error) {
      console.error('[文档状态轮询失败]', error)

      // 暂时不因为一次网络异常就停止轮询。
      // 下一次轮询会尝试重新获取。
    }
  }, POLLING_INTERVAL)
}

// 返回列表
const handleBack = () => {
  router.push({ name: 'Knowledge' })
}

// 上传文档
const handleUpload = () => {
  uploadDialogVisible.value = true
}

// 提交上传文档
const handleSubmit = async (file: File) => {
  if (!knowledgeBaseId.value) {
    ElMessage.error('知识库 ID 无效，请刷新页面重试')
    return
  }

  uploading.value = true
  uploadPercent.value = 0
  uploadAbortController = new AbortController()
  const signal = uploadAbortController.signal
  try {
    // 上传成功后 Store 已本地追加，无需重复拉取
    await documentStore.uploadDocument(knowledgeBaseId.value, file, {
      signal,
      onProgress: (percent) => {
        uploadPercent.value = percent
      },
    })

    ElMessage.success('文档上传成功，正在处理索引...')
    uploadDialogVisible.value = false

    // 重新获取服务端数据，确保状态是最新的
    await documentStore.fetchDocuments(knowledgeBaseId.value)

    // 如果存在 pending / processing 文档，则启动轮询
    startPolling()
  } catch (err) {
    if (isRequestAborted(err)) {
      // 点「停止」才提示；离开页面时组件已卸，不必弹
      if (!uploadLeaving) {
        ElMessage.info('已取消上传')
      }
      return
    }
    console.error('[上传文档失败]', err)
    ElMessage.error('文档上传或处理失败')
  } finally {
    uploadAbortController = null
    uploading.value = false
    uploadPercent.value = 0
  }
}

// 初始化数据
const initialize = async () => {
  if (!knowledgeBaseId.value) {
    ElMessage.error('知识库 ID 无效')
    await router.replace({ name: 'Knowledge' })
    return
  }

  initializing.value = true
  try {
    if (knowledgeBaseStore.knowledgeBases.length === 0) {
      await knowledgeBaseStore.fetchKnowledgeBases()
    }
    if (!knowledgeBase.value) {
      ElMessage.error('知识库不存在')
      await router.replace({ name: 'Knowledge' })
      return
    }
    await documentStore.fetchDocuments(knowledgeBaseId.value)
  } catch (err) {
    console.error('[页面初始化失败]', err)
    ElMessage.error('页面加载失败，请稍后重试')
  } finally {
    initializing.value = false
  }
}

// 删除文档
const handleDeleteDocument = async (documentId: number) => {
  try {
    await ElMessageBox.confirm(
      '删除文档后，其相关内容和向量数据也将无法继续使用，确定要删除吗？',
      '删除文档',
      {
        type: 'warning',
        confirmButtonText: '确定删除',
        cancelButtonText: '取消',
      },
    )
    await documentStore.deleteDocument(knowledgeBaseId.value, documentId)

    ElMessage.success('文档删除成功')
    await documentStore.fetchDocuments(knowledgeBaseId.value)
  } catch (error) {
    if (error === 'cancel' || error === 'close') {
      return
    }

    console.error(error)
    ElMessage.error('文档删除失败')
  }
}

// 失败文档直接重试；已完成文档重新处理前先确认
const handleRetry = async (documentId: number) => {
  if (!knowledgeBaseId.value) return

  const document = documentStore.documents.find((item) => item.id === documentId)
  if (!document) return

  // 重新处理会删除旧向量并再次调用 Embedding，避免误点已完成文档
  if (document.status === 'completed') {
    try {
      await ElMessageBox.confirm(
        `重新处理「${document.name}」会按当前规则重新切分并重建向量。处理完成前，这份文档的检索结果可能不完整。确定继续吗？`,
        '重新处理文档',
        {
          type: 'warning',
          confirmButtonText: '确定重新处理',
          cancelButtonText: '取消',
        },
      )
    } catch (error) {
      // 用户取消或关闭确认框，不属于失败
      if (error === 'cancel' || error === 'close') return
      throw error
    }
  }

  try {
    await documentStore.retryDocument(knowledgeBaseId.value, documentId)

    ElMessage.success(documentReprocessSuccessMessage(document.status))
    // 重启轮询确保状态实时同步
    stopPolling()
    await documentStore.fetchDocuments(knowledgeBaseId.value)
    startPolling()
  } catch (error) {
    // 失败提示和按钮文案保持一致，避免重新处理失败时仍显示「重试」
    const actionLabel = documentReprocessLabel(document.status)
    console.error(`文档${actionLabel}失败:`, error)

    ElMessage.error(`文档${actionLabel}失败，请稍后再试`)

    await documentStore.fetchDocuments(knowledgeBaseId.value)
  }
}

/**
 * 批量删除文档
 * @param documentIds 文档 id 集合
 */
const handleBatchDelete = async (documentIds: number[]) => {
  if (!knowledgeBaseId.value) return

  if (documentIds.length === 0) return

  try {
    await ElMessageBox.confirm(
      `确定要删除选中的 ${documentIds.length} 个文档吗？删除后无法恢复。`,
      '批量删除文档',
      {
        confirmButtonText: '确认删除',
        cancelButtonText: '取消',
        type: 'warning',
      },
    )
  } catch {
    return
  }

  try {
    await documentStore.batchDeleteDocuments(knowledgeBaseId.value, documentIds)
    ElMessage.success(`成功删除 ${documentIds.length} 个文档`)
  } catch (error) {
    console.error('批量删除文档失败:', error)

    ElMessage.error('批量删除失败，请稍后重试')

    await documentStore.fetchDocuments(knowledgeBaseId.value)
  }
}

// 路由 ID 变化时重新加载
watch(
  () => route.params.id,
  async () => {
    // 切换知识库前，先清理旧知识库的轮询
    stopPolling()

    await initialize()
  },
)

onMounted(() => {
  initialize()
})

// 离开页面：停轮询，并打断进行中的上传，避免卸载后回调再改状态
onUnmounted(() => {
  uploadLeaving = true
  stopPolling()
  uploadAbortController?.abort()
  uploadAbortController = null
})
</script>

<template>
  <div class="knowledge-detail-page">
    <!-- 加载骨架屏 -->
    <div v-if="initializing" class="loading-container">
      <el-skeleton :rows="6" animated />
    </div>

    <div v-else>
      <DocumentHeader :knowledge-base="knowledgeBase" @back="handleBack" @upload="handleUpload" />

      <section class="document-section">
        <el-input
          v-model="keyword"
          class="document-search"
          clearable
          placeholder="搜索文档名称"
        />

        <!-- 搜索无结果时不要走 DocumentList 的「还没有文档」，否则会误以为数据被删了 -->
        <p
          v-if="keyword.trim() && filteredDocuments.length === 0 && documentStore.documents.length > 0"
          class="empty-search"
        >
          没有匹配的文档
        </p>

        <DocumentList
          v-else
          :items="filteredDocuments"
          :loading="documentStore.loading"
          :is-retrying="documentStore.isRetrying"
          @delete="handleDeleteDocument"
          @retry="handleRetry"
          @batch-delete="handleBatchDelete"
        />

        <DocumentUploadDialog
          v-model="uploadDialogVisible"
          :submitting="uploading"
          :progress="uploadPercent"
          @submit="handleSubmit"
          @cancel="stopUpload"
        />
      </section>
    </div>
  </div>
</template>

<style scoped>
.knowledge-detail-page {
  height: 100%;
  padding: 28px 32px 36px;
  box-sizing: border-box;
  overflow-y: auto;
  background: var(--el-bg-color-page);
}

.loading-container {
  padding: 32px;
}

.document-section {
  padding-top: 24px;
}

.document-search {
  width: 280px;
  margin: 16px 0;
}

.empty-search {
  margin: 0 0 16px;
  font-size: 14px;
  color: var(--el-text-color-secondary);
}
</style>
