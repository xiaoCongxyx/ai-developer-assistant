/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** 前端 API 根地址；构建期注入，未设置时业务代码回退 127.0.0.1:8000。 */
  readonly VITE_API_BASE_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
