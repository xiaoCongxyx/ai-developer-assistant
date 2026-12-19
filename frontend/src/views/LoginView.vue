<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { resolveSafeRedirect } from '@/utils/safeRedirect'

const router = useRouter()
const authStore = useAuthStore()

const form = reactive({
  username: '',
  password: '',
})
const loading = ref(false)
const errorMessage = ref('')

async function handleSubmit() {
  errorMessage.value = ''
  if (!form.username.trim() || !form.password) {
    errorMessage.value = '请输入用户名和密码'
    return
  }

  loading.value = true
  try {
    await authStore.login({
      username: form.username.trim(),
      password: form.password,
    })

    if (!authStore.isAuthenticated) {
      errorMessage.value = '登录状态未建立，请重试'
      return
    }

    // replace 避免登录页留在历史栈里；目标由守卫与 safeRedirect 共同约束。
    await router.replace(resolveSafeRedirect(router.currentRoute.value.query.redirect))
  } catch (error: unknown) {
    console.error('登录失败', error)
    const err = error as {
      response?: {
        status?: number
        data?: { detail?: unknown }
        headers?: Record<string, unknown>
      }
    }
    const status = err.response?.status
    const detail = err.response?.data?.detail
    const retryAfterRaw = err.response?.headers?.['retry-after']
    const retryAfter = Number(retryAfterRaw)

    if (status === 429) {
      // 与后端登录限流文案对齐；有 Retry-After 则带上秒数
      const base =
        typeof detail === 'string' ? detail : '登录尝试过多，请稍后再试'
      errorMessage.value =
        Number.isFinite(retryAfter) && retryAfter > 0
          ? `${base}（请 ${retryAfter} 秒后再试）`
          : base
    } else if (status === 401) {
      errorMessage.value = '用户名或密码错误'
    } else {
      errorMessage.value = '登录失败，请稍后重试'
    }
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <form class="login-card" @submit.prevent="handleSubmit">
      <h1>登录</h1>
      <p class="login-card__hint">使用已注册账号换取访问令牌</p>

      <label class="field">
        <span>用户名</span>
        <el-input v-model="form.username" autocomplete="username" />
      </label>

      <label class="field">
        <span>密码</span>
        <el-input
          v-model="form.password"
          type="password"
          show-password
          autocomplete="current-password"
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
        登录
      </el-button>

      <p class="login-card__footer">
        还没有账号？
        <router-link :to="{ path: '/register', query: $route.query }">去注册</router-link>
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
