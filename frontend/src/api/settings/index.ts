import request from '@/axios'
import type { PageResult } from '@/api/assistant'

/** 与后端 app/schemas/settings.py 对齐 */
export interface ConfigInfo {
  id: number
  config_key: string
  name: string
  config_value: string
  /** 值类型决定输入控件：猜类型会把 "false" 当成真 */
  value_type: 'str' | 'int' | 'bool' | 'decimal'
  group_code: string
  group_label: string
  remark: string | null
  updated_at: string
}

export interface OperLogInfo {
  id: number
  trace_id: string | null
  user_id: number
  username: string
  module: string
  action: string
  method: string
  path: string
  target_type: string | null
  target_id: number | null
  detail: string | null
  ip: string | null
  status_code: number
  duration_ms: number
  created_at: string
}

/** 一档 provider 的解析结果（后端 app/kb/providers.py 的 Slot） */
export interface ProviderSlot {
  /** 页面或 .env 明确要的那一档 */
  choice: 'local' | 'remote' | 'off'
  /** sys_config 里的原始页面值；null = 页面没设、跟随 .env */
  page_value: string | null
  /** 真正生效的那一档 */
  effective: 'local' | 'remote' | 'off'
  /** page = 页面设置覆盖；env = 环境变量；fallback = 不可用后降级 */
  source: 'page' | 'env' | 'fallback'
  available: boolean
  /** 人话：为什么不可用 / 为什么降级 */
  ready_reason: string | null
  model: string
  /** 生效值与要的不一致（页面标黄） */
  degraded: boolean
}

export interface VectorStats {
  /** 当前生效指纹；off 档为 null */
  fingerprint: string | null
  total: number
  done: number
  /** 向量还在、但不是当前档算的 → 不参与检索，要重灌 */
  stale: number
  failed: number
  pending: number
  unavailable: number
}

export interface RuntimeInfo {
  app_name: string
  app_env: string
  /** 生效值（= embed.effective） */
  embed_provider: string
  embed_model: string
  embed_dim: number
  rerank_provider: string
  rerank_model: string
  llm_model: string
  llm_temperature: number
  embed: ProviderSlot
  rerank: ProviderSlot
  fallback: boolean
  vector: VectorStats
}

/** 空字符串 = 不覆盖 .env */
export type ProviderChoice = '' | 'local' | 'remote' | 'off'

export interface KbProvidersPayload {
  embed_provider: ProviderChoice
  rerank_provider: ProviderChoice
  fallback: boolean
}

export const listConfigsApi = (): Promise<IResponse<ConfigInfo[]>> =>
  request.get({ url: '/settings/configs' })

export const updateConfigsApi = (
  items: { config_key: string; config_value: string }[]
): Promise<IResponse<{ changed: number; changes: string[] }>> =>
  request.put({ url: '/settings/configs', data: { items } })

export const getRuntimeApi = (): Promise<IResponse<RuntimeInfo>> =>
  request.get({ url: '/settings/runtime' })

export const updateKbProvidersApi = (
  data: KbProvidersPayload
): Promise<IResponse<RuntimeInfo>> => request.put({ url: '/settings/kb-providers', data })

/** 一组模型接入（后端 app/services/ai_config.py 的 GroupView） */
export interface AiGroupInfo {
  kind: 'llm' | 'embed' | 'rerank'
  label: string
  /** **页面自己填的**值：输入框回显它，没填就是空框 */
  base_url: string | null
  model: string | null
  /** 库里有没有密钥（有值但解不开时也是 true） */
  api_key_set: boolean
  /** sk-****abcd —— 后端永不回传明文 */
  api_key_masked: string | null
  /** 换过 EAW_SECRET_KEY，旧密文解不开，要重新填 */
  undecryptable: boolean
  /** 按**生效**那份算（页面 + .env 兜底），不是"页面填全了没有" */
  ready: boolean
  /** `.env` 一侧：页面空着时显示成"跟随 .env：xxx" */
  env_base_url: string | null
  env_model: string | null
  env_key_set: boolean
  /** 生效密钥从哪来：page / embed_page（沿用页面向量组）/ env / embed_env / none */
  key_from: 'page' | 'embed_page' | 'env' | 'embed_env' | 'none'
  /** 这一行的值从哪来 */
  source: 'page' | 'env' | 'page+env' | 'none'
}

export interface AiSecretsInfo {
  groups: AiGroupInfo[]
  /** 表结构级约束（vector(1024)），只读 */
  embed_dim: number
}

export interface AiGroupDraft {
  base_url: string
  /** 留空 = 保持原值 */
  api_key: string
  model: string
}

export interface AiProbeResult {
  ok: boolean
  message: string
  status_code?: number | null
  latency_ms: number
}

export const getAiSecretsApi = (): Promise<IResponse<AiSecretsInfo>> =>
  request.get({ url: '/settings/ai-secrets' })

export const saveAiSecretsApi = (
  data: Record<'llm' | 'embed' | 'rerank', AiGroupDraft>
): Promise<IResponse<AiSecretsInfo>> => request.put({ url: '/settings/ai-secrets', data })

export const probeAiApi = (
  data: { kind: string } & AiGroupDraft
): Promise<IResponse<AiProbeResult>> =>
  request.post({ url: '/settings/ai-secrets/probe', data })

export const listOperLogsApi = (params: {
  module?: string
  action?: string
  user_id?: number
  page?: number
  page_size?: number
}): Promise<IResponse<PageResult<OperLogInfo>>> => request.get({ url: '/settings/oper-logs', params })

export const getBannerApi = (): Promise<IResponse<{ text: string; enabled: boolean }>> =>
  request.get({ url: '/settings/banner' })
