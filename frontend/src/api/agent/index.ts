import request from '@/axios'
import type { PageResult } from '@/api/assistant'

/** 与后端 app/schemas/agent.py 对齐 */
export interface AgentTaskInfo {
  id: number
  agent_name: string
  template_key: string
  template_name: string
  trigger_type: 'manual' | 'daily'
  daily_at: string | null
  biz_prompt: string
  enable: number
  last_run_at: string | null
  created_at: string
}

export interface AgentLogInfo {
  id: number
  task_id: number
  status: string
  status_label: string
  trigger_source: string
  output: string | null
  error_msg: string | null
  provider: string | null
  fallback_reason: string | null
  cost_ms: number
  started_at: string
  finished_at: string | null
}

export interface AgentTemplate {
  key: string
  name: string
  desc: string
}

export const listTemplatesApi = (): Promise<IResponse<AgentTemplate[]>> => {
  return request.get({ url: '/agent/templates' })
}

export const listAgentTasksApi = (params: {
  enable?: number
  page?: number
  page_size?: number
}): Promise<IResponse<PageResult<AgentTaskInfo>>> => {
  return request.get({ url: '/agent/tasks', params })
}

export const createAgentTaskApi = (
  data: Record<string, unknown>
): Promise<IResponse<AgentTaskInfo>> => {
  return request.post({ url: '/agent/tasks', data })
}

export const toggleAgentTaskApi = (
  id: number,
  enable: number
): Promise<IResponse<AgentTaskInfo>> => {
  return request.post({ url: `/agent/tasks/${id}/enable`, params: { enable } })
}

export const runAgentTaskApi = (id: number): Promise<IResponse<AgentLogInfo>> => {
  return request.post({ url: `/agent/tasks/${id}/run` })
}

export const listAgentLogsApi = (params: {
  task_id?: number
  status?: string
  page?: number
  page_size?: number
}): Promise<IResponse<PageResult<AgentLogInfo>>> => {
  return request.get({ url: '/agent/logs', params })
}
