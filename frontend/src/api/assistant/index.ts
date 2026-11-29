import request from '@/axios'

/** 与后端 app/schemas/assistant.py 对齐 */
export type Provider = 'real' | 'rule'
export type FallbackReason = 'no_endpoint' | 'timeout' | 'http_5xx' | 'bad_response' | null

export interface ToolTrace {
  tool: string
  policy: string
  ok: boolean
  summary?: string
  args?: Record<string, unknown>
}

export interface AskResult {
  reply: string
  scene: string
  provider: Provider
  degraded: boolean
  fallback_reason: FallbackReason
  tool_trace: ToolTrace[]
  action_ids: number[]
}

export interface SceneInfo {
  scene: string
  tools: { name: string; policy: string }[]
}

export interface ActionItem {
  id: number
  trace_id: string | null
  user_id: number
  intent: string | null
  tool_name: string
  policy: string
  args: Record<string, unknown> | null
  result: Record<string, unknown> | null
  model: string | null
  provider: string | null
  fallback_reason: string | null
  prompt_tokens: number
  completion_tokens: number
  cost_ms: number | null
  sequence: number
  execution_status: string
  review_status: string
  created_at: string | null
}

export interface DraftBasis {
  type: string
  ref: string
  label: string
}

export interface DraftLine {
  item_id: number
  item_code: string
  item_name: string
  unit: string
  qty: string
  unit_price: string
  amount: string
}

/** 草稿内容完全由后端生成；前端只读展示，永不回传 */
export interface DraftPayload {
  supplier_id: number
  supplier_name: string
  dept_id: number | null
  reason: string
  items: DraftLine[]
  total_amount: string
}

export interface Draft {
  id: number
  action_id: number
  draft_type: string
  status: string
  version: number
  payload: DraftPayload
  amount_hint: string | null
  expires_at: string | null
  basis: DraftBasis[]
  snapshot_taken_at: string | null
  confirmed_by: number | null
  confirmed_at: string | null
  remark: string | null
  created_at: string | null
}

export interface DraftChange {
  path: string
  before: unknown
  after: unknown
  kind: 'changed' | 'added' | 'removed'
}

/** 详情多一层 changes：每次 revise 产生的字段级变更 */
export interface DraftDetail extends Draft {
  changes: DraftChange[][]
}

export interface ConfirmResult {
  draft_id: number
  request_id: number
  request_no: string
  total_amount: string
  approval_status: string
  note: string
}

export interface PageResult<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}

export interface SuggestLine {
  item_code?: string
  item_id?: number
  qty: number | string
}

export const askApi = (data: {
  message: string
  scene?: string
}): Promise<IResponse<AskResult>> => {
  return request.post({ url: '/assistant/ask', data })
}

export const getScenesApi = (): Promise<IResponse<SceneInfo[]>> => {
  return request.get({ url: '/assistant/scenes' })
}

export const listActionsApi = (params: {
  page?: number
  page_size?: number
}): Promise<IResponse<PageResult<ActionItem>>> => {
  return request.get({ url: '/assistant/actions', params })
}

export const listDraftsApi = (params: {
  status?: string
  page?: number
  page_size?: number
}): Promise<IResponse<PageResult<Draft>>> => {
  return request.get({ url: '/assistant/drafts', params })
}

export const getDraftApi = (draftId: number): Promise<IResponse<DraftDetail>> => {
  return request.get({ url: `/assistant/drafts/${draftId}` })
}

/** 确定性入口：不走模型也能造草稿，无 key 演示靠它 */
export const suggestDraftApi = (data: {
  items: SuggestLine[]
  supplier_id?: number | null
  reason?: string
}): Promise<IResponse<Draft>> => {
  return request.post({ url: '/assistant/drafts/suggest', data })
}

/**
 * 确认草稿。客户端**只能**提交 version + idempotency_key，
 * 任何 payload / 金额都不会被后端采纳（plan §5.3）。
 */
export const confirmDraftApi = (
  draftId: number,
  data: { version: number; idempotency_key: string }
): Promise<IResponse<ConfirmResult>> => {
  return request.post({ url: `/assistant/drafts/${draftId}/confirm`, data })
}

export const rejectDraftApi = (
  draftId: number,
  data: { comment?: string }
): Promise<IResponse<Draft>> => {
  return request.post({ url: `/assistant/drafts/${draftId}/reject`, data })
}
