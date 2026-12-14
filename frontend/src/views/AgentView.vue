<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { executeTool, getTools, type ToolReference, type ToolSummary } from '@/api/tools'

// 试跑状态
const runningName = ref('')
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

// 构建参数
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
    return
  }

  runningName.value = tool.name
  runErrors.value[tool.name] = ''
  try {
    const response = await executeTool(tool.name, built)
    runResults.value[tool.name] = response.content
    // 检索会带 references；其他工具通常是 null，按空列表展示。
    runReferences.value[tool.name] = response.references ?? []
  } catch (error) {
    console.error('试跑失败', error)
    runErrors.value[tool.name] = '试跑失败，请确认后端已启动'
  } finally {
    runningName.value = ''
  }
}

onMounted(async () => {
  loading.value = true
  loadError.value = ''
  try {
    const response = await getTools()
    tools.value = response.tools
    for (const tool of tools.value) {
      if (tool.tryable) ensureDraft(tool)
    }
  } catch (error) {
    console.error('加载工具列表失败', error)
    loadError.value = '工具列表加载失败，请确认后端已启动'
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div class="agent-container">
    <h2>可用工具</h2>
    <p v-if="loading">加载中</p>
    <p v-else-if="loadError">{{ loadError }}</p>
    <p v-else-if="tools.length === 0">当前没有已注册工具</p>
    <ul v-else>
      <li v-for="tool in tools" :key="tool.name">
        <strong>{{ tool.name }}</strong>
        <p>{{ tool.description }}</p>
        <p v-if="Object.keys(tool.parameters.properties ?? {}).length === 0">无参数</p>
        <ul v-else>
          <li v-for="(schema, paramName) in tool.parameters.properties" :key="paramName">
            {{ paramName }}
            <span v-if="tool.parameters.required?.includes(String(paramName))">（必填）</span>
            ：{{ schema.description }}
          </li>
        </ul>
        <div v-if="tool.tryable && draftArgs[tool.name] && paramEntries(tool).length > 0">
          <label v-for="[paramName, schema] in paramEntries(tool)" :key="paramName">
            {{ paramName }}
            <span v-if="tool.parameters.required?.includes(paramName)">（必填）</span>
            <input v-model="draftArgs[tool.name]![paramName]" :placeholder="schema.description" />
          </label>
        </div>
        <button v-if="tool.tryable" :disabled="runningName === tool.name" @click="handleTry(tool)">
          {{ runningName === tool.name ? '试跑中' : '试跑' }}
        </button>
        <p v-if="runErrors[tool.name]">{{ runErrors[tool.name] }}</p>
        <pre v-if="runResults[tool.name]">{{ runResults[tool.name] }}</pre>
        <div v-if="(runReferences[tool.name] ?? []).length > 0">
          <p>引用</p>
          <ul>
            <li v-for="item in runReferences[tool.name]" :key="item.chunk_id">
              {{ item.document_name || '未命名文档' }}
              <span v-if="item.score != null">（{{ item.score.toFixed(4) }}）</span>
              <p>{{ item.content }}</p>
            </li>
          </ul>
        </div>
      </li>
    </ul>
  </div>
</template>
