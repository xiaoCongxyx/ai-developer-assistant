import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vitest/config'

// 与 Vite 一样解析 @/ → src，方便单测直接 import utils
export default defineConfig({
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  test: {
    environment: 'node',
  },
})
