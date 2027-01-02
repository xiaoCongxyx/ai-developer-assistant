<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { storeToRefs } from 'pinia'
import { ElMessage } from 'element-plus'
import { executeTool, getTools, type ToolReference, type ToolSummary } from '@/api/tools'
import { NO_KB_REFERENCES_WARNING } from '@/constants/chat'
import { useKnowledgeBaseStore } from '@/stores/knowledgeBase'
import { isRequestAborted } from '@/utils/abort'
import { formatAxiosApiError } from '@/utils/apiError'
import { storage } from '@/utils/storage'
import { STORAGE_KEYS } from '@/utils/storage/keys'
import md from '@/utils/markdown'

const knowledgeBaseStore = useKnowledgeBaseStore()
const { knowledgeBases } = storeToRefs(knowledgeBaseStore)

// 试跑状态
const runningName = ref('')
/** 单工具试跑的取消控制器；与工作流 / Code Agent 同一套 Abort。 */
let tryAbortController: AbortController | null = null
const runResults = ref<Record<string, string>>({})
const runErrors = ref<Record<string, string>>({})
const runReferences = ref<Record<string, ToolReference[]>>({})
const draftArgs = ref<Record<string, Record<string, string>>>({})

// 工具列表
const tools = ref<ToolSummary[]>([])
// 加载状态
const loading = ref(false)
// 加载错误
const loadError = ref('')

// 本次页面会话的试跑轨迹：工作流可观测性的最小切口，刷新页面会丢。
interface TraceStep {
  id: number
  toolName: string
  ok: boolean
  summary: string
  at: string
  /** 单步耗时（ms）；参数校验失败等未发请求的步骤可为空 */
  durationMs?: number
}

let traceSeq = 0
const runTrace = ref<TraceStep[]>([])
const workflowRunning = ref(false)
/** 示例工作流进行中的取消控制器；点「停止」时 abort，打断当前工具请求。 */
let workflowAbortController: AbortController | null = null
// 示例工作流的可选范围；空字符串表示不限制知识库。刷新后从 localStorage 恢复。
const savedWorkflowKbId = storage.get<string>(STORAGE_KEYS.AGENT_WORKFLOW_KNOWLEDGE_BASE_ID)
const workflowKnowledgeBaseId = ref(typeof savedWorkflowKbId === 'string' ? savedWorkflowKbId : '')

watch(workflowKnowledgeBaseId, (id) => {
  storage.set(STORAGE_KEYS.AGENT_WORKFLOW_KNOWLEDGE_BASE_ID, id)
})

// 推入试跑轨迹
function pushTrace(toolName: string, ok: boolean, summary: string, durationMs?: number) {
  traceSeq += 1
  runTrace.value = [
    {
      id: traceSeq,
      toolName,
      ok,
      summary,
      at: new Date().toLocaleTimeString(),
      durationMs,
    },
    ...runTrace.value,
  ]
}

// 停止示例工作流
function stopDemoWorkflow() {
  workflowAbortController?.abort()
}

// 停止试跑
function stopTry() {
  tryAbortController?.abort()
}

/** Agent 页统一走 axios 错误契约（detail / 429 / request_id） */
function apiErrorDetail(error: unknown, fallback: string): string {
  return formatAxiosApiError(error, fallback)
}

// Workflow as data：步骤声明与执行引擎分离，加步骤改配置而不是改控制流。
type WorkflowStep =
  | {
      toolName: string
      // 固定参数；可被 knowledge_base_id 等编排层字段合并进去
      args?: Record<string, unknown>
    }
  | {
      toolName: string
      // 用上一步 content 填某个参数名（本 demo 的 truncate 用 content）
      pipeFromPrevious: string
    }

const DEMO_WORKFLOW_STEPS: WorkflowStep[] = [
  { toolName: 'list_documents', args: {} },
  { toolName: 'truncate_content', pipeFromPrevious: 'content' },
]

// 运行示例工作流
async function runDemoWorkflow() {
  if (agentBusy.value) return
  workflowRunning.value = true
  workflowAbortController = new AbortController()
  const signal = workflowAbortController.signal
  const workflowStarted = performance.now()
  let workflowOk = true
  let workflowAborted = false
  try {
    let previousContent = ''

    for (let i = 0; i < DEMO_WORKFLOW_STEPS.length; i++) {
      if (signal.aborted) {
        workflowAborted = true
        workflowOk = false
        break
      }
      const step = DEMO_WORKFLOW_STEPS[i]
      // noUncheckedIndexedAccess 下数组下标可能是 undefined，先收窄再用不断言。
      if (!step) continue
      const stepNo = i + 1

      let args: Record<string, unknown> = {}
      if ('pipeFromPrevious' in step) {
        args = { [step.pipeFromPrevious]: previousContent }
      } else {
        args = { ...(step.args ?? {}) }
        // 编排入口注入范围：只给 list_documents 这类需要库 ID 的第一步
        if (step.toolName === 'list_documents' && workflowKnowledgeBaseId.value.trim()) {
          args.knowledge_base_id = Number(workflowKnowledgeBaseId.value)
        }
      }

      const started = performance.now()
      try {
        const result = await executeTool(step.toolName, args, { signal })
        previousContent = result.content
        pushTrace(
          step.toolName,
          true,
          result.content.trim().slice(0, 80) || '(空结果)',
          Math.round(performance.now() - started),
        )
      } catch (error) {
        if (isRequestAborted(error)) {
          workflowAborted = true
          workflowOk = false
          pushTrace(step.toolName, false, '用户取消', Math.round(performance.now() - started))
          return
        }
        console.error(`示例工作流第 ${stepNo} 步失败`, error)
        const detail = apiErrorDetail(error, `第 ${stepNo} 步失败：${step.toolName}`)
        pushTrace(step.toolName, false, detail, Math.round(performance.now() - started))
        workflowOk = false
        return
      }
    }
  } finally {
    // 端到端合计：成功或中断都记一条，便于观察整条工作流耗时
    pushTrace(
      'workflow',
      workflowOk,
      workflowAborted ? '示例工作流已取消' : workflowOk ? '示例工作流完成' : '示例工作流中断',
      Math.round(performance.now() - workflowStarted),
    )
    workflowAbortController = null
    workflowRunning.value = false
  }
}

// Code Agent：任务型外壳，底层仍走 explain_code / generate_code。
type CodeAgentMode = 'explain_code' | 'generate_code'

// 只恢复模式和语言：粘贴的代码是任务内容，不当偏好落盘。
const savedCodeAgentMode = storage.get<string>(STORAGE_KEYS.AGENT_CODE_AGENT_MODE)
const savedCodeAgentLanguage = storage.get<string>(STORAGE_KEYS.AGENT_CODE_AGENT_LANGUAGE)

const codeAgentMode = ref<CodeAgentMode>(
  savedCodeAgentMode === 'explain_code' || savedCodeAgentMode === 'generate_code'
    ? savedCodeAgentMode
    : 'explain_code',
)

const codeAgentLanguage = ref(
  typeof savedCodeAgentLanguage === 'string' && savedCodeAgentLanguage.trim()
    ? savedCodeAgentLanguage
    : 'python',
)

const codeAgentInput = ref('')
const codeAgentRunning = ref(false)
/** Code Agent 进行中的取消控制器；与示例工作流同一套 Abort 思路。 */
let codeAgentAbortController: AbortController | null = null
const codeAgentResult = ref('')
const codeAgentError = ref('')

/** 任一长任务进行中：互斥，避免并行 executeTool 把轨迹和取消状态搅乱 */
const agentBusy = computed(
  () => workflowRunning.value || codeAgentRunning.value || !!runningName.value,
)

// 停止 Code Agent
function stopCodeAgent() {
  codeAgentAbortController?.abort()
}

// 切换解释/生成：落盘偏好，并清掉旧输出，避免当成当前任务结果。
watch(codeAgentMode, (mode) => {
  storage.set(STORAGE_KEYS.AGENT_CODE_AGENT_MODE, mode)
  codeAgentResult.value = ''
  codeAgentError.value = ''
})

// 切换语言时落盘
watch(codeAgentLanguage, (language) => {
  storage.set(STORAGE_KEYS.AGENT_CODE_AGENT_LANGUAGE, language)
})

// Code Agent 结果 HTML
const codeAgentResultHtml = computed(() => {
  if (!codeAgentResult.value) return ''
  return md.render(codeAgentResult.value)
})

// 复制 Code Agent 原文（Markdown/代码），不复制渲染后的 HTML
async function copyCodeAgentResult() {
  if (!codeAgentResult.value) return
  try {
    await navigator.clipboard.writeText(codeAgentResult.value)
    ElMessage.success('已复制到剪贴板')
  } catch (error) {
    console.error('复制 Code Agent 结果失败', error)
    ElMessage.error('复制失败，请检查浏览器剪贴板权限')
  }
}

// 复制某个工具的试跑输出；按工具名取 runResults
async function copyToolResult(toolName: string) {
  const content = runResults.value[toolName]
  if (!content) return
  try {
    await navigator.clipboard.writeText(content)
    ElMessage.success('已复制到剪贴板')
  } catch (error) {
    console.error('复制试跑结果失败', error)
    ElMessage.error('复制失败，请检查浏览器剪贴板权限')
  }
}

// 运行 Code Agent
async function runCodeAgent() {
  const input = codeAgentInput.value.trim()
  if (!input) {
    codeAgentError.value =
      codeAgentMode.value === 'explain_code' ? '请粘贴要解释的代码' : '请填写生成需求'
    return
  }

  if (agentBusy.value) return

  codeAgentRunning.value = true
  codeAgentAbortController = new AbortController()
  const signal = codeAgentAbortController.signal
  codeAgentError.value = ''
  codeAgentResult.value = ''
  const toolName = codeAgentMode.value
  const args =
    toolName === 'explain_code'
      ? { code: input, language: codeAgentLanguage.value.trim() || 'python' }
      : { requirement: input, language: codeAgentLanguage.value.trim() || 'python' }

  const started = performance.now()
  try {
    const response = await executeTool(toolName, args, { signal })
    codeAgentResult.value = response.content
    pushTrace(
      toolName,
      true,
      response.content.trim().slice(0, 80) || '(空结果)',
      Math.round(performance.now() - started),
    )
  } catch (error) {
    if (isRequestAborted(error)) {
      // 用户主动停止：记轨迹，不写 error 红条
      pushTrace(toolName, false, '用户取消', Math.round(performance.now() - started))
      return
    }
    console.error('Code Agent 运行失败', error)
    codeAgentError.value = apiErrorDetail(error, '运行失败，请确认后端已启动')
    pushTrace(toolName, false, codeAgentError.value, Math.round(performance.now() - started))
  } finally {
    codeAgentAbortController = null
    codeAgentRunning.value = false
  }
}

// 是否长文本参数
function isLongTextParam(paramName: string) {
  return ['code', 'content', 'requirement', 'query'].includes(paramName)
}

// 是否知识库 ID 参数
function isKnowledgeBaseIdParam(paramName: string) {
  return paramName === 'knowledge_base_id'
}

// 构建参数对象
function buildArguments(tool: ToolSummary): Record<string, unknown> | string {
  ensureDraft(tool)
  const draft = draftArgs.value[tool.name] ?? {}
  const properties = tool.parameters.properties ?? {}
  const args: Record<string, unknown> = {}

  for (const key of Object.keys(properties)) {
    const raw = draft[key] ?? ''
    const required = tool.parameters.required?.includes(key) ?? false
    if (!raw.trim()) {
      if (required) return `请填写必填参数：${key}`
      continue
    }

    const type = properties[key]?.type
    if (type === 'integer' || type === 'number') {
      const num = Number(raw)
      if (Number.isNaN(num)) return `参数 ${key} 需要是数字`
      args[key] = type === 'integer' ? Math.trunc(num) : num
      continue
    }
    if (type === 'boolean') {
      if (raw === 'true' || raw === 'false') {
        args[key] = raw === 'true'
        continue
      }
      return `参数 ${key} 需要填写 true 或 false`
    }
    args[key] = raw
  }
  return args
}

// 确保草稿
function ensureDraft(tool: ToolSummary) {
  if (draftArgs.value[tool.name]) return
  const initial: Record<string, string> = {}
  for (const key of Object.keys(tool.parameters.properties ?? {})) {
    initial[key] = ''
  }
  draftArgs.value[tool.name] = initial
}

// 获取参数列表
function paramEntries(tool: ToolSummary) {
  return Object.entries(tool.parameters.properties ?? {})
}

// 试跑
async function handleTry(tool: ToolSummary) {
  const built = buildArguments(tool)
  if (typeof built === 'string') {
    runErrors.value[tool.name] = built
    pushTrace(tool.name, false, built)
    return
  }

  if (agentBusy.value) return

  runningName.value = tool.name
  tryAbortController = new AbortController()
  const signal = tryAbortController.signal
  runErrors.value[tool.name] = ''
  const started = performance.now()
  try {
    const response = await executeTool(tool.name, built, { signal })
    runResults.value[tool.name] = response.content
    // 检索会带 references；其他工具通常是 null，按空列表展示。
    runReferences.value[tool.name] = response.references ?? []

    // 检索类工具：带了知识库却无引用时，与 Chat 同一句诚实提示
    if (
      tool.name === 'search_knowledge_base' &&
      built.knowledge_base_id != null &&
      (response.references?.length ?? 0) === 0
    ) {
      ElMessage.warning(NO_KB_REFERENCES_WARNING)
    }

    const preview = response.content.trim().slice(0, 80) || '(空结果)'
    pushTrace(tool.name, true, preview, Math.round(performance.now() - started))
  } catch (error) {
    if (isRequestAborted(error)) {
      // 用户主动停止：记轨迹，不写该工具的 error 红条
      pushTrace(tool.name, false, '用户取消', Math.round(performance.now() - started))
      return
    }
    console.error('试跑失败', error)
    const detail = apiErrorDetail(error, '试跑失败，请确认后端已启动')
    runErrors.value[tool.name] = detail
    pushTrace(tool.name, false, detail, Math.round(performance.now() - started))
  } finally {
    tryAbortController = null
    runningName.value = ''
  }
}

onMounted(async () => {
  loading.value = true
  loadError.value = ''
  try {
    // 知识库列表失败时 store 会兜底成 []，不阻断工具列表。
    const [response] = await Promise.all([getTools(), knowledgeBaseStore.fetchKnowledgeBases()])
    tools.value = response.tools
    for (const tool of tools.value) {
      if (tool.tryable) ensureDraft(tool)
    }
    // 持久化的工作流库 ID 可能已删：校验后清掉，避免脏选择
    if (workflowKnowledgeBaseId.value) {
      const stillExists = knowledgeBases.value.some(
        (item) => String(item.id) === workflowKnowledgeBaseId.value,
      )
      if (!stillExists) workflowKnowledgeBaseId.value = ''
    }
  } catch (error) {
    console.error('加载工具列表失败', error)
    loadError.value = apiErrorDetail(error, '工具列表加载失败，请确认后端已启动')
  } finally {
    loading.value = false
  }
})

onUnmounted(() => {
  // 离开页面：打断进行中的工具请求，避免卸载后回调再改状态
  workflowAbortController?.abort()
  workflowAbortController = null
  codeAgentAbortController?.abort()
  codeAgentAbortController = null
  tryAbortController?.abort()
  tryAbortController = null
  // 强制清 busy，防止 finally 竞态导致再次进入页面仍互斥
  workflowRunning.value = false
  codeAgentRunning.value = false
  runningName.value = ''
})
</script>

<template>
  <div class="agent-view">
    <div class="page-header">
      <div class="header-left">
        <h2>智能体工具</h2>
        <p>查看已注册工具，并在控制台试跑。模型契约与控制台表单可以不同。</p>
      </div>
      <div class="page-header__actions">
        <el-select
          v-model="workflowKnowledgeBaseId"
          clearable
          filterable
          placeholder="工作流知识库（可选）"
          style="width: 220px"
          :disabled="agentBusy || loading || !!loadError"
        >
          <el-option
            v-for="item in knowledgeBases"
            :key="item.id"
            :label="`${item.name}（${item.id}）`"
            :value="String(item.id)"
          />
        </el-select>
        <el-button
          type="primary"
          plain
          :loading="workflowRunning"
          :disabled="
            loading || !!loadError || tools.length === 0 || (agentBusy && !workflowRunning)
          "
          @click="runDemoWorkflow"
        >
          运行示例工作流
        </el-button>
        <el-button plain :disabled="!workflowRunning" @click="stopDemoWorkflow"> 停止 </el-button>
      </div>
    </div>

    <div v-if="loading" class="loading-container">
      <el-skeleton :rows="5" animated />
    </div>

    <el-alert v-else-if="loadError" :title="loadError" type="error" show-icon :closable="false" />

    <el-empty v-else-if="tools.length === 0" description="当前没有已注册工具" />

    <template v-else>
      <section class="code-agent">
        <div class="code-agent__header">
          <h3>Code Agent</h3>
          <p class="muted">专用入口：底层仍调用已注册的 explain_code / generate_code。</p>
        </div>

        <div class="code-agent__controls">
          <el-radio-group v-model="codeAgentMode" :disabled="agentBusy">
            <el-radio-button label="explain_code">解释代码</el-radio-button>
            <el-radio-button label="generate_code">生成代码</el-radio-button>
          </el-radio-group>
          <el-input
            v-model="codeAgentLanguage"
            style="width: 140px"
            placeholder="language"
            :disabled="agentBusy"
          />
          <el-button
            type="primary"
            :loading="codeAgentRunning"
            :disabled="agentBusy && !codeAgentRunning"
            @click="runCodeAgent"
          >
            运行
          </el-button>
          <el-button plain :disabled="!codeAgentRunning" @click="stopCodeAgent"> 停止 </el-button>
        </div>

        <el-input
          v-model="codeAgentInput"
          type="textarea"
          :rows="8"
          :placeholder="
            codeAgentMode === 'explain_code' ? '粘贴要解释的代码' : '用自然语言描述要生成的代码'
          "
          :disabled="agentBusy"
        />

        <el-alert
          v-if="codeAgentError"
          class="code-agent__alert"
          :title="codeAgentError"
          type="error"
          show-icon
          :closable="false"
        />

        <div v-if="codeAgentResult" class="code-agent__result-wrap">
          <div class="code-agent__result-actions">
            <el-button text type="primary" @click="copyCodeAgentResult">
              复制结果
            </el-button>
          </div>
          <div
            class="code-agent__result markdown-body"
            v-html="codeAgentResultHtml"
          />
        </div>
      </section>

      <section v-if="runTrace.length > 0" class="run-trace">
        <div class="run-trace__header">
          <h3>试跑轨迹</h3>
          <el-button text type="primary" @click="runTrace = []">清空</el-button>
        </div>
        <ol class="run-trace__list">
          <li v-for="step in runTrace" :key="step.id" class="run-trace__item">
            <span class="run-trace__meta">
              <el-tag :type="step.ok ? 'success' : 'danger'" size="small">
                {{ step.ok ? '成功' : '失败' }}
              </el-tag>
              <code>{{ step.toolName === 'workflow' ? '工作流合计' : step.toolName }}</code>
              <span class="muted">{{ step.at }}</span>
              <span v-if="step.durationMs != null" class="muted">{{ step.durationMs }} ms</span>
            </span>
            <p class="run-trace__summary">{{ step.summary }}</p>
          </li>
        </ol>
      </section>

      <div class="tool-list">
        <article v-for="tool in tools" :key="tool.name" class="tool-card">
          <header class="tool-card__header">
            <div class="tool-card__title">
              <h3>{{ tool.name }}</h3>
              <el-tag v-if="tool.tryable" size="small" type="success">可试跑</el-tag>
              <el-tag v-else size="small" type="info">仅展示</el-tag>
            </div>
            <p class="tool-card__description">{{ tool.description }}</p>
          </header>

          <section class="tool-card__section">
            <h4>参数契约</h4>
            <p v-if="Object.keys(tool.parameters.properties ?? {}).length === 0" class="muted">
              无参数
            </p>
            <ul v-else class="param-list">
              <li v-for="(schema, paramName) in tool.parameters.properties" :key="paramName">
                <code>{{ paramName }}</code>
                <span v-if="tool.parameters.required?.includes(String(paramName))" class="required">
                  必填
                </span>
                <span class="muted">{{ schema.description }}</span>
              </li>
            </ul>
          </section>

          <section
            v-if="tool.tryable && draftArgs[tool.name] && paramEntries(tool).length > 0"
            class="tool-card__section"
          >
            <h4>试跑参数</h4>
            <div class="try-form">
              <label
                v-for="[paramName, schema] in paramEntries(tool)"
                :key="paramName"
                class="try-field"
              >
                <span class="try-field__label">
                  {{ paramName }}
                  <span v-if="tool.parameters.required?.includes(paramName)" class="required">
                    必填
                  </span>
                </span>
                <el-input
                  v-if="isLongTextParam(paramName)"
                  v-model="draftArgs[tool.name]![paramName]"
                  type="textarea"
                  :rows="6"
                  :placeholder="schema.description"
                  :disabled="agentBusy"
                />
                <el-select
                  v-else-if="isKnowledgeBaseIdParam(paramName)"
                  v-model="draftArgs[tool.name]![paramName]"
                  clearable
                  filterable
                  placeholder="不选则不限制知识库"
                  :disabled="agentBusy"
                >
                  <el-option
                    v-for="item in knowledgeBases"
                    :key="item.id"
                    :label="`${item.name}（${item.id}）`"
                    :value="String(item.id)"
                  />
                </el-select>
                <el-input
                  v-else
                  v-model="draftArgs[tool.name]![paramName]"
                  :placeholder="schema.description"
                  :disabled="agentBusy"
                />
              </label>
            </div>
          </section>

          <footer v-if="tool.tryable" class="tool-card__actions">
            <el-button
              type="primary"
              :loading="runningName === tool.name"
              :disabled="agentBusy && runningName !== tool.name"
              @click="handleTry(tool)"
            >
              {{ runningName === tool.name ? '试跑中' : '试跑' }}
            </el-button>
            <el-button plain :disabled="runningName !== tool.name" @click="stopTry">
              停止
            </el-button>
          </footer>

          <el-alert
            v-if="runErrors[tool.name]"
            class="tool-card__alert"
            :title="runErrors[tool.name]"
            type="error"
            show-icon
            :closable="false"
          />

          <section v-if="runResults[tool.name]" class="tool-card__section">
            <div class="tool-card__section-head">
              <h4>输出</h4>
              <el-button text type="primary" @click="copyToolResult(tool.name)">
                复制
              </el-button>
            </div>
            <pre class="result-block">{{ runResults[tool.name] }}</pre>
          </section>

          <section v-if="(runReferences[tool.name] ?? []).length > 0" class="tool-card__section">
            <h4>引用</h4>
            <ul class="reference-list">
              <li v-for="item in runReferences[tool.name]" :key="item.chunk_id">
                <div class="reference-list__meta">
                  <strong>{{ item.document_name || '未命名文档' }}</strong>
                  <span v-if="item.score != null" class="muted">
                    {{ item.score.toFixed(4) }}
                  </span>
                </div>
                <p>{{ item.content }}</p>
              </li>
            </ul>
          </section>
        </article>
      </div>
    </template>
  </div>
</template>

<style scoped>
.agent-view {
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

.page-header__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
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

.loading-container {
  padding: 20px 8px;
}

.code-agent {
  margin-bottom: 20px;
  padding: 16px 18px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
  background: var(--el-bg-color);
}

.code-agent__header h3 {
  margin: 0 0 4px;
  font-size: 16px;
}

.code-agent__header p {
  margin: 0 0 14px;
}

.code-agent__controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-bottom: 12px;
}

.code-agent__alert {
  margin-top: 12px;
}

.code-agent__result-wrap {
  margin-top: 12px;
}

.code-agent__result-actions {
  display: flex;
  justify-content: flex-end;
  margin-bottom: 4px;
}

.code-agent__result {
  margin-top: 0;
  padding: 12px 14px;
  border-radius: 8px;
  background: var(--el-fill-color-light);
  overflow-x: auto;
}

.run-trace {
  margin-bottom: 20px;
  padding: 16px 18px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
  background: var(--el-bg-color);
}

.run-trace__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.run-trace__header h3 {
  margin: 0;
  font-size: 16px;
}

.run-trace__list {
  margin: 0;
  padding: 0;
  list-style: none;
}

.run-trace__item + .run-trace__item {
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--el-border-color-extra-light);
}

.run-trace__meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
}

.run-trace__summary {
  margin: 0;
  font-size: 13px;
  color: var(--el-text-color-regular);
  word-break: break-all;
}

.tool-list {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.tool-card {
  padding: 18px 20px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
  background: var(--el-bg-color);
}

.tool-card__header {
  margin-bottom: 14px;
}

.tool-card__title {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.tool-card__title h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.tool-card__description {
  margin: 0;
  line-height: 1.6;
  color: var(--el-text-color-regular);
  font-size: 14px;
}

.tool-card__section {
  margin-top: 14px;
}

.tool-card__section h4 {
  margin: 0 0 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--el-text-color-secondary);
}

.param-list,
.reference-list {
  margin: 0;
  padding-left: 18px;
}

.param-list li,
.reference-list li {
  margin-bottom: 8px;
  line-height: 1.5;
  color: var(--el-text-color-regular);
  font-size: 13px;
}

.param-list code {
  margin-right: 6px;
  padding: 1px 6px;
  border-radius: 4px;
  background: var(--el-fill-color-light);
  color: var(--el-text-color-primary);
  font-size: 12px;
}

.required {
  margin-right: 6px;
  color: var(--el-color-danger);
  font-size: 12px;
}

.muted {
  color: var(--el-text-color-secondary);
}

.try-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.try-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.try-field :deep(.el-select) {
  width: 100%;
}

.try-field__label {
  font-size: 13px;
  color: var(--el-text-color-regular);
}

.tool-card__actions {
  margin-top: 14px;
}

.tool-card__alert {
  margin-top: 12px;
}

.tool-card__section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.tool-card__section-head h4 {
  margin: 0;
}

.result-block {
  margin: 0;
  padding: 12px 14px;
  overflow-x: auto;
  border-radius: 8px;
  background: var(--el-fill-color-light);
  color: var(--el-text-color-primary);
  font-size: 13px;
  line-height: 1.55;
  white-space: pre-wrap;
  word-break: break-word;
}

.reference-list__meta {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
}

.reference-list p {
  margin: 0;
  color: var(--el-text-color-regular);
}

.agent-view::-webkit-scrollbar {
  width: 6px;
}

.agent-view::-webkit-scrollbar-thumb {
  background: var(--el-border-color-darker);
  border-radius: 3px;
}

.agent-view::-webkit-scrollbar-track {
  background: transparent;
}

:deep(.el-empty) {
  margin: 40px 0;
}
</style>
