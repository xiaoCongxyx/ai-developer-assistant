import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

import MainLayout from '@/layouts/MainLayout.vue'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: "/",
      component: MainLayout,
      children: [
        {
          path: '',
          redirect: '/chat'
        },

        {
          path: 'chat',
          name: 'Chat',
          component: () => import('@/views/ChatView.vue')
        },

        {
          path: 'prompt',
          name: 'Prompt',
          component: () => import('@/views/PromptView.vue')
        },

        {
          path: 'knowledge',
          name: 'Knowledge',
          component: () => import('@/views/KnowledgeView.vue'),
          children:[
            {
              path: ':id',
              name: 'KnowledgeDetail',
              component: () => import('@/views/KnowledgeDetail.vue'),
              props: true
            }
          ]
        },

        {
          path: 'agent',
          name: 'Agent',
          component: () => import('@/views/AgentView.vue')
        },

        {
          path: 'settings',
          name: 'Settings',
          component: () => import('@/views/SettingsView.vue')
        },

        {
          path: 'document-jobs',
          name: 'DocumentJobs',
          component: () => import('@/views/DocumentJobsView.vue')
        }
      ]
    },
    {
      path: '/login',
      name: 'Login',
      component: () => import('@/views/LoginView.vue'),
    },
    {
      path: '/register',
      name: 'Register',
      component: () => import('@/views/RegisterView.vue'),
    },
  ],
})

// 公共路径
const publicPaths = new Set(['/login', '/register'])
// 路由守卫
router.beforeEach(async (to) => {
  const authStore = useAuthStore()

  // 刷新后要等会话恢复完再决定去哪，避免闪一下业务页再踢回登录。
  if (!authStore.bootstrapped) {
    await authStore.bootstrap()
  }

  // 是否登录
  const loggedIn = authStore.isAuthenticated

  // 如果未登录且不是公共路径，则跳转到登录页
  if (!loggedIn && !publicPaths.has(to.path)) {
    return { path: '/login', query: { redirect: to.fullPath } }
  }

  // 如果已登录且访问登录/注册页，则跳转到首页
  if (loggedIn && (to.path === '/login' || to.path === '/register')) {
    return { path: '/chat' }
  }

  return true
})

export default router
