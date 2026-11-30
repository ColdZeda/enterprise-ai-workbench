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

export interface RuntimeInfo {
  app_name: string
  app_env: string
  embed_provider: string
  embed_model: string
  embed_dim: number
  rerank_provider: string
  rerank_model: string
  llm_model: string
  llm_temperature: number
}

export const listConfigsApi = (): Promise<IResponse<ConfigInfo[]>> =>
  request.get({ url: '/settings/configs' })

export const updateConfigsApi = (
  items: { config_key: string; config_value: string }[]
): Promise<IResponse<{ changed: number; changes: string[] }>> =>
  request.put({ url: '/settings/configs', data: { items } })

export const getRuntimeApi = (): Promise<IResponse<RuntimeInfo>> =>
  request.get({ url: '/settings/runtime' })

export const listOperLogsApi = (params: {
  module?: string
  action?: string
  user_id?: number
  page?: number
  page_size?: number
}): Promise<IResponse<PageResult<OperLogInfo>>> => request.get({ url: '/settings/oper-logs', params })

export const getBannerApi = (): Promise<IResponse<{ text: string; enabled: boolean }>> =>
  request.get({ url: '/settings/banner' })
