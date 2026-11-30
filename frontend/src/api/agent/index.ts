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

/* ---------------------------------------------------------------- 4B 搭建 */

/** 与后端 app/schemas/agent_build.py 对齐 */
export interface AgentConfigInfo {
  id: number
  code: string
  name: string
  mode: 'simple' | 'advanced'
  mode_label: string
  instruction: string
  tools: string[]
  chain: { tool: string; args: Record<string, unknown> }[]
  step_count: number
  enable: number
  remark: string | null
  updated_at: string
}

export interface AgentToolInfo {
  name: string
  policy: string
  menu_code: string
  description: string
  parameters: Record<string, unknown>
}

export interface AgentStepInfo {
  seq: number
  tool: string
  args: Record<string, unknown>
  ok: boolean
  cost_ms: number
  summary: string | null
  error: string | null
}

export interface AgentRecordInfo {
  id: number
  config_id: number
  config_name: string
  mode: 'simple' | 'advanced'
  input_text: string
  steps: AgentStepInfo[]
  output: string | null
  status: string
  provider: string | null
  fallback_reason: string | null
  cost_ms: number
  created_by: number
  started_at: string
  finished_at: string | null
}

export const listAgentToolsApi = (): Promise<IResponse<AgentToolInfo[]>> => {
  return request.get({ url: '/agent/tools' })
}

export const listAgentConfigsApi = (params: {
  mode?: 'simple' | 'advanced'
  page?: number
  page_size?: number
}): Promise<IResponse<PageResult<AgentConfigInfo>>> => {
  return request.get({ url: '/agent/configs', params })
}

export const saveAgentConfigApi = (data: {
  id?: number
  code: string
  name: string
  mode: 'simple' | 'advanced'
  instruction: string
  tools: string[]
  chain: { tool: string; args: Record<string, unknown> }[]
  enable: number
  remark?: string | null
}): Promise<IResponse<AgentConfigInfo>> => {
  return request.post({ url: '/agent/configs', data })
}

export const toggleAgentConfigApi = (
  id: number,
  enable: number
): Promise<IResponse<AgentConfigInfo>> => {
  return request.post({ url: `/agent/configs/${id}/enable`, params: { enable } })
}

export const runAgentConfigApi = (
  id: number,
  input: string
): Promise<IResponse<AgentRecordInfo>> => {
  return request.post({ url: `/agent/configs/${id}/run`, data: { input } })
}

export const listAgentRecordsApi = (params: {
  config_id?: number
  status?: string
  page?: number
  page_size?: number
}): Promise<IResponse<PageResult<AgentRecordInfo>>> => {
  return request.get({ url: '/agent/records', params })
}
