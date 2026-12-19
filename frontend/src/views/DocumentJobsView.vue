<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  getDocumentJobStats,
  getDeadLetter,
  replayDeadLetter,
  replayDeadLetterById,
  purgeMissingDeadLetter,
  removeDeadLetterItem,
  type DocumentJobStats,
  type DeadLetterItem,
} from '@/api/documentJobs'
import { PENDING_BACKLOG_WARN } from '@/constants/queue'
import { storage } from '@/utils/storage'
import { STORAGE_KEYS } from '@/utils/storage/keys'

const AUTO_REFRESH_MS = 10_000


function readAutoRefreshPreference(): boolean {
  const saved = storage.get<boolean>(STORAGE_KEYS.DOCUMENT_JOBS_AUTO_REFRESH)
  // 从未设置过：默认开启
  return saved === null ? true : saved
}

const stats = ref<DocumentJobStats | null>(null)
const items = ref<DeadLetterItem[]>([])
const loading = ref(false)
const acting = ref(false)
const autoRefresh = ref(readAutoRefreshPreference())
const lastRefreshedAt = ref<Date | null>(null)

let timer: ReturnType<typeof setInterval> | null = null

function errorDetail(error: unknown): string {
  const detail = (error as { response?: { data?: { detail?: string } } })?.response
    ?.data?.detail
  return typeof detail === 'string' ? detail : ''
}

function formatTime(date: Date): string {
  return date.toLocaleTimeString('zh-CN', { hour12: false })
}

async function confirmAction(message: string, title: string): Promise<boolean> {
  try {
    await ElMessageBox.confirm(message, title, {
      type: 'warning',
      confirmButtonText: '确定',
      cancelButtonText: '取消',
    })
    return true
  } catch {
    // 用户取消：不弹错误 Toast
    return false
  }
}

async function refresh(options?: { silent?: boolean }) {
  const silent = options?.silent === true
  if (!silent) loading.value = true
  try {
    stats.value = await getDocumentJobStats()
    const dead = await getDeadLetter(50)
    items.value = dead.items
    // 仅成功时更新，避免失败后显示假新鲜时间
    lastRefreshedAt.value = new Date()
  } catch (error) {
    console.error(error)
    // 定时静默刷新失败不弹 Toast，避免刷屏
    if (!silent) {
      ElMessage.error(errorDetail(error) || '加载队列状态失败')
    }
  } finally {
    if (!silent) loading.value = false
  }
}

function stopAutoRefresh() {
  if (timer !== null) {
    clearInterval(timer)
    timer = null
  }
}

function startAutoRefresh() {
  stopAutoRefresh()
  timer = setInterval(() => {
    // 写操作或手动刷新进行中跳过，避免请求堆积与表格闪烁
    if (acting.value || loading.value) return
    void refresh({ silent: true })
  }, AUTO_REFRESH_MS)
}

function onVisibilityChange() {
  if (document.visibilityState === 'hidden') {
    stopAutoRefresh()
    return
  }
  // 回到前台：尊重开关；开着则先静默拉一次再启表
  if (!autoRefresh.value) return
  void refresh({ silent: true })
  startAutoRefresh()
}

async function onReplay() {
  if ((stats.value?.dead ?? 0) <= 0 && items.value.length === 0) {
    ElMessage.warning('死信队列为空，没有可重放的任务')
    return
  }

  const ok = await confirmAction(
    '将从死信取出一条：重置文档为 pending 并入主队列，是否继续？',
    '重放一条',
  )
  if (!ok) return

  acting.value = true
  try {
    const res = await replayDeadLetter()
    ElMessage.success(`已重放文档 ${res.document_id}`)
    await refresh()
  } catch (error) {
    console.error(error)
    const detail = errorDetail(error) || '重放失败'
    // 空队列用 warning，避免当成系统崩溃
    if (detail.includes('死信队列为空')) {
      ElMessage.warning(detail)
    } else {
      ElMessage.error(detail)
    }
    await refresh()
  } finally {
    acting.value = false
  }
}

async function onPurgeMissing() {
  const ok = await confirmAction(
    '将批量清除当前列表中 DB 已不存在的死信项，是否继续？',
    '清理幽灵',
  )
  if (!ok) return

  acting.value = true
  try {
    const res = await purgeMissingDeadLetter(50)
    ElMessage.success(`已清理 ${res.purged_count} 条幽灵项`)
    await refresh()
  } catch (error) {
    console.error(error)
    ElMessage.error(errorDetail(error) || '清理失败')
  } finally {
    acting.value = false
  }
}

async function onReplayRow(row: DeadLetterItem) {
  if (row.missing) return
  const ok = await confirmAction(
    `将文档 ${row.document_id} 从死信取出：重置为 pending 并入主队列，是否继续？`,
    '重放此条',
  )
  if (!ok) return

  acting.value = true
  try {
    const res = await replayDeadLetterById(row.document_id)
    ElMessage.success(`已重放文档 ${res.document_id}`)
    await refresh()
  } catch (error) {
    console.error(error)
    ElMessage.error(errorDetail(error) || '重放失败')
    await refresh()
  } finally {
    acting.value = false
  }
}

async function onRemoveRow(row: DeadLetterItem) {
  if (!row.missing) return
  const ok = await confirmAction(
    `确定从死信清除文档 ${row.document_id}？`,
    '清除幽灵项',
  )
  if (!ok) return

  acting.value = true
  try {
    const res = await removeDeadLetterItem(row.document_id)
    ElMessage.success(`已清除幽灵项 ${res.document_id}`)
    await refresh()
  } catch (error) {
    console.error(error)
    ElMessage.error(errorDetail(error) || '清除失败')
  } finally {
    acting.value = false
  }
}

watch(autoRefresh, (enabled) => {
  storage.set(STORAGE_KEYS.DOCUMENT_JOBS_AUTO_REFRESH, enabled)
  if (enabled) startAutoRefresh()
  else stopAutoRefresh()
})

onMounted(() => {
  void refresh()
  if (autoRefresh.value) startAutoRefresh()
  document.addEventListener('visibilitychange', onVisibilityChange)
})

onUnmounted(() => {
  stopAutoRefresh()
  document.removeEventListener('visibilitychange', onVisibilityChange)
})
</script>

<template>
  <div class="document-jobs-view">
    <div class="page-header">
      <div class="header-left">
        <h2>队列运维</h2>
        <p>
          文档处理主队列 / 死信 / worker 心跳（需登录
          <template v-if="autoRefresh">；每 10 秒自动刷新</template>）
        </p>
      </div>
      <div class="header-toolbar">
        <span v-if="lastRefreshedAt" class="last-refreshed">
          上次刷新 {{ formatTime(lastRefreshedAt) }}
        </span>
        <div class="auto-refresh">
          <span>自动刷新</span>
          <el-switch v-model="autoRefresh" />
        </div>
        <el-button :loading="loading" @click="refresh()">刷新</el-button>
        <el-button type="primary" :loading="acting" @click="onReplay">重放一条</el-button>
        <el-button type="warning" :loading="acting" @click="onPurgeMissing">清理幽灵</el-button>
      </div>
    </div>

    <div v-if="stats" class="stats-row">
      <div class="stat-card">
        <div class="stat-label">待处理 pending</div>
        <div
          class="stat-value"
          :class="{ 'is-alert': (stats.pending ?? 0) >= PENDING_BACKLOG_WARN }"
        >
          {{ stats.pending }}
        </div>
      </div>
      <div class="stat-card">
        <div class="stat-label">死信 dead</div>
        <div
          class="stat-value"
          :class="{ 'is-alert': (stats.dead ?? 0) > 0 }"
        >
          {{ stats.dead }}
        </div>
      </div>
      <div class="stat-card">
        <div class="stat-label">worker</div>
        <div class="stat-value" :class="{ 'is-stale': stats.worker === 'stale' }">
          {{ stats.worker }}
        </div>
      </div>
      <div class="stat-card">
        <div class="stat-label">在线实例</div>
        <div class="stat-value">{{ stats.worker_count }}</div>
      </div>
    </div>

    <div v-if="stats && stats.worker_ids.length" class="worker-ids">
      <span class="worker-ids__label">在线实例</span>
      <el-tag
        v-for="id in stats.worker_ids"
        :key="id"
        size="small"
        type="info"
        class="worker-ids__tag"
      >
        {{ id }}
      </el-tag>
    </div>
    <div v-else-if="stats && stats.worker === 'stale'" class="worker-ids muted">
      当前无在线 worker 心跳
    </div>

    <el-table :data="items" v-loading="loading" empty-text="死信为空" class="dead-table">
      <el-table-column prop="document_id" label="文档 ID" width="100" />
      <el-table-column prop="name" label="名称" min-width="140">
        <template #default="{ row }">
          <template v-if="row.missing">—</template>
          <router-link
            v-else-if="row.knowledge_base_id"
            class="kb-link"
            :to="`/knowledge/${row.knowledge_base_id}`"
          >
            {{ row.name }}
          </router-link>
          <span v-else>{{ row.name }}</span>
        </template>
      </el-table-column>
      <el-table-column prop="status" label="状态" width="100">
        <template #default="{ row }">
          {{ row.missing ? '—' : row.status }}
        </template>
      </el-table-column>
      <el-table-column label="幽灵" width="80">
        <template #default="{ row }">
          <el-tag :type="row.missing ? 'danger' : 'success'" size="small">
            {{ row.missing ? '是' : '否' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="error_message" label="错误" min-width="180" show-overflow-tooltip />
      <el-table-column label="操作" width="120" fixed="right">
        <template #default="{ row }">
          <el-button
            v-if="row.missing"
            link
            type="danger"
            :loading="acting"
            @click="onRemoveRow(row)"
          >
            清除
          </el-button>
          <el-button
            v-else
            link
            type="primary"
            :loading="acting"
            @click="onReplayRow(row)"
          >
            重放
          </el-button>
        </template>
      </el-table-column>
    </el-table>
  </div>
</template>

<style scoped>
.document-jobs-view {
  height: 100%;
  padding: 24px 28px;
  box-sizing: border-box;
  overflow-y: auto;
  background: var(--el-bg-color-page);
}

.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 24px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.header-left {
  min-width: 0;
  flex: 1 1 auto;
}

.header-left h2 {
  margin: 0 0 6px;
  font-size: 20px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.header-left p {
  margin: 0;
  color: var(--el-text-color-secondary);
  font-size: 14px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 单行工具条：不换行，避免按钮落成两排错位 */
.header-toolbar {
  display: flex;
  flex-wrap: nowrap;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  flex: 0 0 auto;
}

.last-refreshed {
  font-size: 13px;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.auto-refresh {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.stats-row {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 20px;
}

.stat-card {
  padding: 14px 16px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
  background: var(--el-bg-color);
}

.stat-label {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  margin-bottom: 8px;
}

.stat-value {
  font-size: 22px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.stat-value.is-stale,
.stat-value.is-alert {
  color: var(--el-color-danger);
}

.worker-ids {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 16px;
}

.worker-ids__label {
  font-size: 13px;
  color: var(--el-text-color-secondary);
  margin-right: 4px;
}

.dead-table {
  width: 100%;
}

.muted {
  color: var(--el-text-color-placeholder);
}

.kb-link {
  color: var(--el-color-primary);
  text-decoration: none;
}

.kb-link:hover {
  text-decoration: underline;
}

@media (max-width: 1100px) {
  .page-header {
    flex-wrap: wrap;
    align-items: flex-start;
  }

  .header-toolbar {
    width: 100%;
    justify-content: flex-start;
    overflow-x: auto;
  }

  .stats-row {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
