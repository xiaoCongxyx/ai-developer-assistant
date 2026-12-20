<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { storeToRefs } from 'pinia'
import { getReady, type ReadyResponse } from '@/api/health'
import type { PublicSettings } from '@/api/settings'
import { PENDING_BACKLOG_WARN } from '@/constants/queue'
import { usePublicSettingsStore } from '@/stores/publicSettings'

const publicSettingsStore = usePublicSettingsStore()
// storeToRefs：模板里仍写 settings / loading，且保持响应式
const { settings, loading, loadError } = storeToRefs(publicSettingsStore)

const ready = ref<ReadyResponse | null>(null)
const readyError = ref('')
const readyLoading = ref(false)
const lastReadyAt = ref<Date | null>(null)

const READY_AUTO_REFRESH_MS = 15_000
let readyTimer: ReturnType<typeof setInterval> | null = null

function formatReadyTime(date: Date): string {
  return date.toLocaleTimeString('zh-CN', { hour12: false })
}

/** 软指标告警：不代表 /ready 失败，只提示去运维页处理 */
const queueWarning = computed(() => {
  const q = ready.value?.queue
  if (!q || q.error) return ''
  if (q.worker === 'stale') {
    return '文档 worker 心跳已过期（stale），请检查 document-worker 是否在跑。'
  }
  if ((q.dead ?? 0) > 0) {
    return `死信积压 ${q.dead} 条，可前往队列运维重放或清理。`
  }
  // pending 少量是正常排队；超过阈值再提示，避免上传 1 份就刷黄条
  if ((q.pending ?? 0) >= PENDING_BACKLOG_WARN) {
    return `待处理文档 ${q.pending} 条（≥${PENDING_BACKLOG_WARN}），可前往队列运维查看吞吐。`
  }
  return ''
})

/** 与 queueWarning 共用阈值，给 pending 数字加高亮 */
const pendingBacklog = computed(() => {
  const pending = ready.value?.queue?.pending ?? 0
  return pending >= PENDING_BACKLOG_WARN
})

/** 死信只要有积压就高亮（没有「少量正常」的说法） */
const deadBacklog = computed(() => (ready.value?.queue?.dead ?? 0) > 0)

type SettingsRow = { key: keyof PublicSettings; label: string; hint: string }
type SettingsGroup = { title: string; rows: SettingsRow[] }

// 按业务域分组：字段多了以后运维更好扫，也方便面试讲配置画像组织
const settingGroups: SettingsGroup[] = [
  {
    title: '模型',
    rows: [
      { key: 'llm_model', label: '对话模型', hint: '聊天与工具调用使用的模型名' },
      { key: 'llm_base_url', label: '模型服务地址', hint: 'OpenAI 兼容接口的 Base URL' },
      { key: 'embedding_model', label: '向量模型', hint: '文档向量化使用的 Embedding 模型' },
    ],
  },
  {
    title: '向量库',
    rows: [
      { key: 'qdrant_host', label: 'Qdrant 主机', hint: '向量库存放地址' },
      { key: 'qdrant_port', label: 'Qdrant 端口', hint: '向量库服务端口' },
      { key: 'qdrant_collection_name', label: 'Collection', hint: '文档片段所在的集合名' },
      {
        key: 'qdrant_prefer_grpc',
        label: 'Qdrant 使用 gRPC',
        hint: 'true 需映射 6334；false 走 HTTP（与默认 Compose 一致）',
      },
    ],
  },
  {
    title: '限流与上下文',
    rows: [
      { key: 'chat_rate_limit', label: '聊天限流次数', hint: '每用户时间窗口内最多请求次数' },
      { key: 'chat_rate_window_seconds', label: '限流窗口（秒）', hint: '限流计数的时间窗口' },
      {
        key: 'login_fail_limit',
        label: '登录失败限流次数',
        hint: '窗口内密码错误达到次数后返回 429',
      },
      {
        key: 'login_fail_window_seconds',
        label: '登录失败限流窗口（秒）',
        hint: '登录失败计数的时间窗口',
      },
      { key: 'chat_history_max_messages', label: '历史消息窗口', hint: '拼 prompt 时最多带入的历史条数' },
      {
        key: 'chat_history_summary_refresh_every',
        label: '摘要刷新增量',
        hint: '历史再增加这么多条后重算摘要',
      },
    ],
  },
  {
    title: 'RAG 索引与召回',
    rows: [
      {
        key: 'retrieval_relative_score_ratio',
        label: '检索相对阈值',
        hint: '只保留分数 ≥ 最高分×该比例的片段',
      },
      {
        key: 'retrieval_max_chunks_per_document',
        label: '每文档 Chunk 上限',
        hint: '同一文档最多保留几条，提升结果多样性',
      },
      {
        key: 'retrieval_top_k',
        label: '检索 Top-K',
        hint: '向量库先取多少条，再去做重与相对阈值',
      },
      {
        key: 'chunk_size',
        label: '切分块大小',
        hint: '每块最大字符数；改后需重跑文档才作用于旧向量',
      },
      {
        key: 'chunk_overlap',
        label: '切分重叠',
        hint: '相邻块重叠字符数，减轻答案卡在切缝上',
      },
    ],
  },
  {
    title: 'Agent',
    rows: [
      {
        key: 'tool_call_timeout_seconds',
        label: '工具调用超时（秒）',
        hint: '单个工具 asyncio.wait_for 的截止时间',
      },
      {
        key: 'tool_call_max_retries',
        label: '工具失败重试次数',
        hint: '失败后再试几次；0=不重试（总共只跑 1 次）',
      },
      {
        key: 'agent_max_tool_steps',
        label: 'Agent 工具轮次上限',
        hint: '主循环最多跑几轮工具调用，防止无限循环',
      },
      {
        key: 'agent_max_search_steps',
        label: '检索次数上限',
        hint: '需要检索时最多调用 search 几次（含强制首检）',
      },
    ],
  },
  {
    title: '观测',
    rows: [
      {
        key: 'access_log_slow_request_ms',
        label: '慢请求阈值（ms）',
        hint: '访问日志超过该耗时升为 warning',
      },
    ],
  },
]

// 穷尽检查：PublicSettings 有字段却没进任何分组时，type-check 会红
type CoveredSettingsKey = (typeof settingGroups)[number]['rows'][number]['key']
type MissingSettingsKey = Exclude<keyof PublicSettings, CoveredSettingsKey>
type AssertAllSettingsCovered = [MissingSettingsKey] extends [never]
  ? true
  : `设置页缺少字段: ${MissingSettingsKey & string}`

const _assertAllSettingsCovered: AssertAllSettingsCovered = true
void _assertAllSettingsCovered

async function loadReady(options?: { silent?: boolean }) {
  // 定时静默刷新不抢手动按钮的 loading，避免按钮一直转圈
  if (!options?.silent) readyLoading.value = true
  readyError.value = ''
  try {
    ready.value = await getReady()
    // 仅成功时更新，避免失败后显示假新鲜时间
    lastReadyAt.value = new Date()
  } catch (error: unknown) {
    const axiosError = error as { response?: { data?: ReadyResponse } }
    // 503 时后端仍返回 checks，优先展示分项，而不是只显示「加载失败」。
    if (axiosError.response?.data?.checks) {
      ready.value = axiosError.response.data
      lastReadyAt.value = new Date()
      return
    }
    console.error('加载就绪状态失败', error)
    readyError.value = '就绪状态加载失败，请确认后端已启动'
  } finally {
    if (!options?.silent) readyLoading.value = false
  }
}

function stopReadyAutoRefresh() {
  if (readyTimer !== null) {
    clearInterval(readyTimer)
    readyTimer = null
  }
}

function startReadyAutoRefresh() {
  stopReadyAutoRefresh()
  readyTimer = setInterval(() => {
    // 手动刷新进行中跳过，避免请求堆积
    if (readyLoading.value) return
    void loadReady({ silent: true })
  }, READY_AUTO_REFRESH_MS)
}

function onReadyVisibilityChange() {
  if (document.visibilityState === 'hidden') {
    stopReadyAutoRefresh()
    return
  }
  // 回到前台：先拉一次再开定时器，避免干等一个周期
  void loadReady({ silent: true })
  startReadyAutoRefresh()
}

async function refreshPublicSettings() {
  // force：忽略缓存，运维改 env 重启后可立刻看到新窗口/限流数字
  await publicSettingsStore.loadOnce({ force: true })
}

onMounted(async () => {
  // 与 Chat 共用公开配置缓存；Chat 先打开过则这里不会重复请求
  await publicSettingsStore.loadOnce()

  await loadReady()
  startReadyAutoRefresh()
  document.addEventListener('visibilitychange', onReadyVisibilityChange)
})

onUnmounted(() => {
  stopReadyAutoRefresh()
  document.removeEventListener('visibilitychange', onReadyVisibilityChange)
})
</script>

<template>
  <div class="settings-view">
    <div class="page-header">
      <div class="header-left">
        <h2>系统设置</h2>
        <p>只读查看当前运行环境。API Key 不会下发到浏览器。</p>
      </div>
      <div class="header-toolbar">
        <span v-if="lastReadyAt" class="last-refreshed">
          上次刷新 {{ formatReadyTime(lastReadyAt) }}
        </span>
        <el-button :loading="loading" @click="refreshPublicSettings">
          刷新公开配置
        </el-button>
        <el-button :loading="readyLoading" @click="loadReady()">刷新就绪状态</el-button>
      </div>
    </div>

    <div v-if="loading" class="loading-container">
      <el-skeleton :rows="6" animated />
    </div>

    <el-alert
      v-else-if="loadError"
      :title="loadError"
      type="error"
      show-icon
      :closable="false"
    />

    <div v-else-if="settings" class="settings-card">
      <el-alert
        class="settings-card__tip"
        title="当前为只读环境画像。修改配置请走服务器环境变量或 .env，而不是这个页面。"
        type="info"
        show-icon
        :closable="false"
      />

      <section
        v-for="group in settingGroups"
        :key="group.title"
        class="settings-group"
      >
        <h3 class="settings-group__title">{{ group.title }}</h3>
        <dl class="settings-list">
          <div v-for="row in group.rows" :key="row.key" class="settings-row">
            <dt>
              <span class="settings-row__label">{{ row.label }}</span>
              <span class="settings-row__hint">{{ row.hint }}</span>
            </dt>
            <dd>
              <code>{{ settings[row.key] }}</code>
            </dd>
          </div>
        </dl>
      </section>
    </div>

    <div v-if="ready" class="settings-card settings-card--ready">
      <el-alert
        class="settings-card__tip"
        :title="ready.success ? '服务就绪' : '服务未就绪（部分依赖异常）'"
        :type="ready.success ? 'success' : 'warning'"
        show-icon
        :closable="false"
      />
      <dl class="settings-list">
        <div v-for="(value, key) in ready.checks" :key="key" class="settings-row">
          <dt>
            <span class="settings-row__label">{{ key }}</span>
          </dt>
          <dd>
            <code :class="{ 'is-error': value !== 'ok' }">{{ value }}</code>
          </dd>
        </div>
      </dl>

      <div v-if="ready.queue" class="queue-soft">
        <el-alert
          v-if="queueWarning"
          class="queue-soft__alert"
          :title="queueWarning"
          type="warning"
          show-icon
          :closable="false"
        />
        <div class="queue-soft__title">queue（软指标，不单独导致 503）</div>
        <template v-if="ready.queue.error">
          <code class="is-error">{{ ready.queue.error }}</code>
        </template>
        <dl v-else class="settings-list">
          <div class="settings-row">
            <dt><span class="settings-row__label">pending</span></dt>
            <dd>
              <code :class="{ 'is-error': pendingBacklog }">
                {{ ready.queue.pending }}
              </code>
            </dd>
          </div>
          <div class="settings-row">
            <dt><span class="settings-row__label">dead</span></dt>
            <dd>
              <code :class="{ 'is-error': deadBacklog }">
                {{ ready.queue.dead }}
              </code>
            </dd>
          </div>
          <div class="settings-row">
            <dt><span class="settings-row__label">worker</span></dt>
            <dd>
              <code :class="{ 'is-error': ready.queue.worker === 'stale' }">
                {{ ready.queue.worker }}
                <template v-if="ready.queue.worker_count != null">
                  （{{ ready.queue.worker_count }}）
                </template>
              </code>
            </dd>
          </div>
          <div
            v-if="ready.queue.worker_ids && ready.queue.worker_ids.length"
            class="settings-row"
          >
            <dt><span class="settings-row__label">worker_ids</span></dt>
            <dd><code>{{ ready.queue.worker_ids.join(', ') }}</code></dd>
          </div>
        </dl>
        <router-link class="queue-soft__link" to="/document-jobs">
          前往队列运维
        </router-link>
      </div>
    </div>

    <el-alert
      v-else-if="readyError"
      class="settings-card--ready"
      :title="readyError"
      type="error"
      show-icon
      :closable="false"
    />
  </div>
</template>

<style scoped>
.settings-view {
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
  margin-bottom: 28px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--el-border-color-lighter);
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
}

.header-toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: nowrap;
}

.last-refreshed {
  font-size: 13px;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.loading-container {
  padding: 20px 8px;
}

.settings-card {
  padding: 18px 20px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
  background: var(--el-bg-color);
}

.settings-card--ready {
  margin-top: 16px;
}

.settings-card__tip {
  margin-bottom: 18px;
}

.settings-group + .settings-group {
  margin-top: 1.5rem;
}

.settings-group__title {
  margin: 0 0 0.75rem;
  font-size: 0.95rem;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.settings-list {
  margin: 0;
}

.settings-row {
  display: grid;
  grid-template-columns: minmax(160px, 220px) 1fr;
  gap: 12px 20px;
  padding: 14px 0;
  border-bottom: 1px solid var(--el-border-color-extra-light);
}

.settings-row:last-child {
  border-bottom: none;
  padding-bottom: 0;
}

.settings-row:first-of-type {
  padding-top: 0;
}

.settings-row__label {
  display: block;
  margin-bottom: 4px;
  font-size: 14px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.settings-row__hint {
  display: block;
  font-size: 12px;
  line-height: 1.4;
  color: var(--el-text-color-secondary);
}

.settings-row dd {
  margin: 0;
  display: flex;
  align-items: center;
}

.settings-row code {
  padding: 6px 10px;
  border-radius: 6px;
  background: var(--el-fill-color-light);
  color: var(--el-text-color-primary);
  font-size: 13px;
  word-break: break-all;
}

.settings-row code.is-error {
  color: var(--el-color-danger);
}

.queue-soft {
  margin-top: 18px;
  padding-top: 16px;
  border-top: 1px solid var(--el-border-color-extra-light);
}

.queue-soft__alert {
  margin-bottom: 12px;
}

.queue-soft__title {
  margin-bottom: 12px;
  font-size: 14px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.queue-soft code.is-error {
  padding: 6px 10px;
  border-radius: 6px;
  background: var(--el-fill-color-light);
  color: var(--el-color-danger);
  font-size: 13px;
}

.queue-soft__link {
  display: inline-block;
  margin-top: 12px;
  font-size: 13px;
  color: var(--el-color-primary);
  text-decoration: none;
}

.queue-soft__link:hover {
  text-decoration: underline;
}

.settings-view::-webkit-scrollbar {
  width: 6px;
}

.settings-view::-webkit-scrollbar-thumb {
  background: var(--el-border-color-darker);
  border-radius: 3px;
}

.settings-view::-webkit-scrollbar-track {
  background: transparent;
}

@media (max-width: 720px) {
  .settings-row {
    grid-template-columns: 1fr;
    gap: 8px;
  }
}
</style>
