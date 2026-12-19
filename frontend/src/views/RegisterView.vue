<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { register as registerApi } from '@/api/auth'
import { useAuthStore } from '@/stores/auth'
import { resolveSafeRedirect } from '@/utils/safeRedirect'

const router = useRouter()
const authStore = useAuthStore()

const form = reactive({
  username: '',
  email: '',
  password: '',
})
const loading = ref(false)
const errorMessage = ref('')

function readErrorDetail(error: unknown) {
  const axiosError = error as {
    response?: {
      status?: number
      data?: { detail?: unknown }
      headers?: Record<string, unknown>
    }
  }
  const status = axiosError.response?.status
  const detail = axiosError.response?.data?.detail
  const base =
    typeof detail === 'string' && detail.trim()
      ? detail
      : '注册失败，请稍后重试'

  // 注册后会立刻 login；撞上限流时与登录页一样展示 Retry-After 秒数
  if (status === 429) {
    const retryAfter = Number(axiosError.response?.headers?.['retry-after'])
    if (Number.isFinite(retryAfter) && retryAfter > 0) {
      return `${base}（请 ${retryAfter} 秒后再试）`
    }
  }
  return base
}

async function handleSubmit() {
  errorMessage.value = ''
  const username = form.username.trim()
  const email = form.email.trim()
  const password = form.password

  if (!username || !email || !password) {
    errorMessage.value = '请填写用户名、邮箱和密码'
    return
  }
  if (username.length < 3) {
    errorMessage.value = '用户名至少 3 个字符'
    return
  }
  if (password.length < 8) {
    errorMessage.value = '密码至少 8 位'
    return
  }

  loading.value = true
  try {
    // 先创建用户，再立刻登录拿 token，少一次手动登录。
    await registerApi({ username, email, password })
    await authStore.login({ username, password })

    if (!authStore.isAuthenticated) {
      errorMessage.value = '注册成功但登录状态未建立，请前往登录'
      return
    }

    await router.replace(resolveSafeRedirect(router.currentRoute.value.query.redirect))
  } catch (error) {
    console.error('注册失败', error)
    errorMessage.value = readErrorDetail(error)
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <form class="login-card" @submit.prevent="handleSubmit">
      <h1>注册</h1>
      <p class="login-card__hint">创建账号后会自动登录进入系统</p>

      <label class="field">
        <span>用户名</span>
        <el-input v-model="form.username" autocomplete="username" />
      </label>

      <label class="field">
        <span>邮箱</span>
        <el-input v-model="form.email" type="email" autocomplete="email" />
      </label>

      <label class="field">
        <span>密码</span>
        <el-input
          v-model="form.password"
          type="password"
          show-password
          autocomplete="new-password"
        />
      </label>

      <el-alert
        v-if="errorMessage"
        :title="errorMessage"
        type="error"
        show-icon
        :closable="false"
      />

      <el-button type="primary" native-type="submit" :loading="loading" style="width: 100%">
        注册并登录
      </el-button>

      <p class="login-card__footer">
        已有账号？
        <router-link :to="{ path: '/login', query: $route.query }">去登录</router-link>
      </p>
    </form>
  </div>
</template>

<style scoped>
.login-page {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: var(--el-bg-color-page);
}

.login-card {
  width: 100%;
  max-width: 380px;
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 28px 24px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 12px;
  background: var(--el-bg-color);
}

.login-card h1 {
  margin: 0;
  font-size: 22px;
}

.login-card__hint {
  margin: 0 0 4px;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.login-card__footer {
  margin: 4px 0 0;
  text-align: center;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.login-card__footer a {
  color: var(--el-color-primary);
  text-decoration: none;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 13px;
  color: var(--el-text-color-regular);
}
</style>
