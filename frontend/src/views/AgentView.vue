<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { getTools, type ToolSummary, executeTool } from '@/api/tools'

const TRYABLE_TOOLS = new Set(['get_current_time', 'truncate_content'])

const runningName = ref('')
const runResults = ref<Record<string, string>>({})
const runErrors = ref<Record<string, string>>({})

const tools = ref<ToolSummary[]>([])
const loading = ref(false)
const loadError = ref('')

function canTry(name: string) {
  return TRYABLE_TOOLS.has(name)
}

async function handleTry(tool: ToolSummary) {
  runningName.value = tool.name
  runErrors.value[tool.name] = ''
  try {
    const args =
      tool.name === 'truncate_content' ? { content: '前端转 AI 应用开发。'.repeat(40) } : {}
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
