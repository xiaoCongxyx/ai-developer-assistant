<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { getTools, type ToolSummary, executeTool } from '@/api/tools'

const TRYABLE_TOOLS = new Set(['get_current_time', 'truncate_content'])

const runningName = ref('')
const runResults = ref<Record<string, string>>({})
const runErrors = ref<Record<string, string>>({})
const draftArgs = ref<Record<string, Record<string, string>>>({})

const tools = ref<ToolSummary[]>([])
const loading = ref(false)
const loadError = ref('')

function canTry(name: string) {
  return TRYABLE_TOOLS.has(name)
}

function ensureDraft(tool: ToolSummary) {
  if (draftArgs.value[tool.name]) return
  const initial: Record<string, string> = {}
  for (const key of Object.keys(tool.parameters.properties ?? {})) {
    initial[key] = ''
  }
  draftArgs.value[tool.name] = initial
}

function paramEntries(tool: ToolSummary) {
  return Object.entries(tool.parameters.properties ?? {})
}

async function handleTry(tool: ToolSummary) {
  ensureDraft(tool)
  const args = { ...draftArgs.value[tool.name] }
  for (const key of tool.parameters.required ?? []) {
    if (!args[key]?.trim()) {
      runErrors.value[tool.name] = `请填写必填参数：${key}`
      return
    }
  }

  runningName.value = tool.name
  runErrors.value[tool.name] = ''
  try {
    // 表单值先全部按字符串提交。数字等类型转换下一步再按 schema 处理。
    const response = await executeTool(tool.name, args)
    runResults.value[tool.name] = response.content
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
      if (canTry(tool.name)) ensureDraft(tool)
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
        <div v-if="canTry(tool.name) && draftArgs[tool.name] && paramEntries(tool).length > 0">
          <label v-for="[paramName, schema] in paramEntries(tool)" :key="paramName">
            {{ paramName }}
            <span v-if="tool.parameters.required?.includes(paramName)">（必填）</span>
            <input
              v-model="draftArgs[tool.name]![paramName]"
              :placeholder="schema.description"
            />
          </label>
        </div>
        <button
          v-if="canTry(tool.name)"
          :disabled="runningName === tool.name"
          @click="handleTry(tool)"
        >
          {{ runningName === tool.name ? '试跑中' : '试跑' }}
        </button>
        <p v-if="runErrors[tool.name]">{{ runErrors[tool.name] }}</p>
        <pre v-if="runResults[tool.name]">{{ runResults[tool.name] }}</pre>
      </li>
    </ul>
  </div>
</template>
