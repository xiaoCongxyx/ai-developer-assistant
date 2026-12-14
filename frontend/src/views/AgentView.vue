<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { getTools, type ToolSummary } from '@/api/tools'

const tools = ref<ToolSummary[]>([])
const loading = ref(false)
const loadError = ref('')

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
      </li>
    </ul>
  </div>
</template>
