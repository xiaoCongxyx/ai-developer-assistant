import type { PublicSettings } from '@/api/settings'

export type SettingsRow = { key: keyof PublicSettings; label: string; hint: string }
export type SettingsGroup = { title: string; rows: SettingsRow[] }

// 按业务域分组：字段多了以后运维更好扫，也方便面试讲配置画像组织
export const settingGroups: SettingsGroup[] = [
  {
    title: '模型',
    rows: [
      { key: 'llm_model', label: '对话模型', hint: '聊天与工具调用使用的模型名' },
      { key: 'llm_base_url', label: '模型服务地址', hint: 'OpenAI 兼容接口的 Base URL' },
      { key: 'embedding_model', label: '向量模型', hint: '文档向量化使用的 Embedding 模型' },
    ],
  },
  {
    title: '向量库',
    rows: [
      { key: 'qdrant_host', label: 'Qdrant 主机', hint: '向量库存放地址' },
      { key: 'qdrant_port', label: 'Qdrant 端口', hint: '向量库服务端口' },
      { key: 'qdrant_collection_name', label: 'Collection', hint: '文档片段所在的集合名' },
      {
        key: 'qdrant_prefer_grpc',
        label: 'Qdrant 使用 gRPC',
        hint: 'true 需映射 6334；false 走 HTTP（与默认 Compose 一致）',
      },
    ],
  },
  {
    title: '限流与上下文',
    rows: [
      { key: 'chat_rate_limit', label: '聊天限流次数', hint: '每用户时间窗口内最多请求次数' },
      { key: 'chat_rate_window_seconds', label: '限流窗口（秒）', hint: '限流计数的时间窗口' },
      {
        key: 'login_fail_limit',
        label: '登录失败限流次数',
        hint: '窗口内密码错误达到次数后返回 429',
      },
      {
        key: 'login_fail_window_seconds',
        label: '登录失败限流窗口（秒）',
        hint: '登录失败计数的时间窗口',
      },
      { key: 'chat_history_max_messages', label: '历史消息窗口', hint: '拼 prompt 时最多带入的历史条数' },
      {
        key: 'chat_history_summary_refresh_every',
        label: '摘要刷新增量',
        hint: '历史再增加这么多条后重算摘要',
      },
    ],
  },
  {
    title: 'RAG 索引与召回',
    rows: [
      {
        key: 'retrieval_relative_score_ratio',
        label: '检索相对阈值',
        hint: '只保留分数 ≥ 最高分×该比例的片段',
      },
      {
        key: 'retrieval_max_chunks_per_document',
        label: '每文档 Chunk 上限',
        hint: '同一文档最多保留几条，提升结果多样性',
      },
      {
        key: 'retrieval_top_k',
        label: '检索 Top-K',
        hint: '向量库先取多少条，再去做重与相对阈值',
      },
      {
        key: 'chunk_size',
        label: '切分块大小',
        hint: '每块最大字符数；改后需重跑文档才作用于旧向量',
      },
      {
        key: 'chunk_overlap',
        label: '切分重叠',
        hint: '相邻块重叠字符数，减轻答案卡在切缝上',
      },
    ],
  },
  {
    title: 'Agent',
    rows: [
      {
        key: 'tool_call_timeout_seconds',
        label: '工具调用超时（秒）',
        hint: '单个工具 asyncio.wait_for 的截止时间',
      },
      {
        key: 'tool_call_max_retries',
        label: '工具失败重试次数',
        hint: '失败后再试几次；0=不重试（总共只跑 1 次）',
      },
      {
        key: 'agent_max_tool_steps',
        label: 'Agent 工具轮次上限',
        hint: '主循环最多跑几轮工具调用，防止无限循环',
      },
      {
        key: 'agent_max_search_steps',
        label: '检索次数上限',
        hint: '需要检索时最多调用 search 几次（含强制首检）',
      },
    ],
  },
  {
    title: '观测',
    rows: [
      {
        key: 'access_log_slow_request_ms',
        label: '慢请求阈值（ms）',
        hint: '访问日志超过该耗时升为 warning',
      },
    ],
  },
]

// 穷尽检查：PublicSettings 有字段却没进任何分组时，type-check 会红
type CoveredSettingsKey = (typeof settingGroups)[number]['rows'][number]['key']
type MissingSettingsKey = Exclude<keyof PublicSettings, CoveredSettingsKey>
type AssertAllSettingsCovered = [MissingSettingsKey] extends [never]
  ? true
  : `设置页缺少字段: ${MissingSettingsKey & string}`

const _assertAllSettingsCovered: AssertAllSettingsCovered = true
void _assertAllSettingsCovered
