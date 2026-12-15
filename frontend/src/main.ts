import { createApp } from 'vue'
import { createPinia } from 'pinia'

import './assets/styles/reset.css'
import './assets/styles/variables.css'
import './assets/styles/global.css'

import 'highlight.js/styles/github.css'
import './assets/styles/markdown.css'

import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'

import 'element-plus/theme-chalk/dark/css-vars.css' // 引入 EP 暗色基础变量
import '@/assets/styles/theme.css' // 你的自定义主题变量，放后面覆盖

import { useAuthStore } from '@/stores/auth'
import App from './App.vue'
import router from './router'

const app = createApp(App)
const pinia = createPinia()

app.use(pinia)
app.use(router)
app.use(ElementPlus)

const authStore = useAuthStore()
authStore.bootstrap().finally(() => {
  app.mount('#app')
})
