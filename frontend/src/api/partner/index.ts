import request from '@/axios'
import type { PageResult } from '@/api/assistant'

/** 与后端 app/schemas/partner.py 对齐 */
export interface PartnerConfigInfo {
  id: number
  user_id: number
  real_name: string
  username: string
  partner_type: string
  partner_type_label: string
  data_scope: number
  data_scope_label: string
  menu_codes: string[]
  default_ratio: number | string
  enable: number
  remark: string | null
  created_at: string
}

export interface PartnerRuleInfo {
  id: number
  user_id: number
  real_name: string
  settle_type: string
  settle_type_label: string
  ratio: number | string
  settle_condition: Record<string, unknown> | null
  min_amount: number | string | null
  enable: number
  created_at: string
}

export interface PartnerPerformanceInfo {
  id: number
  user_id: number
  real_name: string
  order_id: number | null
  order_no: string | null
  performance_amount: number | string
  ratio: number | string
  estimate_amount: number | string
  period: string
  remark: string | null
  created_at: string
}

export interface SettleFlowInfo {
  id: number
  user_id: number
  real_name: string
  settle_type: string
  settle_type_label: string
  order_id: number | null
  performance_id: number | null
  base_amount: number | string
  ratio: number | string
  settle_amount: number | string
  status: string
  status_label: string
  settle_at: string | null
  remark: string | null
  created_at: string
}

export interface PerformanceSummary {
  performance_amount: number | string
  estimate_amount: number | string
  note: string
}

export interface SettleSummary {
  count: number
  settle_amount: number | string
  pending_amount: number | string
  settled_amount: number | string
}

/** 值照抄 models/partner.py 的常量 */
export const PARTNER_TYPE_OPTIONS = [
  { value: 'business', label: '业务合伙人' },
  { value: 'production', label: '生产合伙人' },
  { value: 'resource', label: '资源合伙人' },
  { value: 'career', label: '事业合伙人' }
]

export const SETTLE_TYPE_OPTIONS = [
  { value: 'order', label: '按订单结算' },
  { value: 'performance', label: '按业绩结算' }
]

export const SETTLE_STATUS_OPTIONS = [
  { value: 'pending', label: '待结算' },
  { value: 'settled', label: '已结算' },
  { value: 'cancelled', label: '已作废' }
]

export const listConfigsApi = (): Promise<IResponse<PartnerConfigInfo[]>> => {
  return request.get({ url: '/partner/configs' })
}

export const saveConfigApi = (
  data: Record<string, unknown>
): Promise<IResponse<PartnerConfigInfo>> => {
  return request.post({ url: '/partner/configs', data })
}

export const listRulesApi = (): Promise<IResponse<PartnerRuleInfo[]>> => {
  return request.get({ url: '/partner/rules' })
}

export const saveRuleApi = (data: Record<string, unknown>): Promise<IResponse<PartnerRuleInfo>> => {
  return request.post({ url: '/partner/rules', data })
}

export const listPerformancesApi = (params: {
  period?: string
  page?: number
  page_size?: number
}): Promise<IResponse<PageResult<PartnerPerformanceInfo> & { summary: PerformanceSummary }>> => {
  return request.get({ url: '/partner/performances', params })
}

export const createPerformanceApi = (
  data: Record<string, unknown>
): Promise<IResponse<PartnerPerformanceInfo & { settle_skip_reason: string | null }>> => {
  return request.post({ url: '/partner/performances', data })
}

export const listSettlesApi = (params: {
  status?: string
  page?: number
  page_size?: number
}): Promise<IResponse<PageResult<SettleFlowInfo> & { summary: SettleSummary }>> => {
  return request.get({ url: '/partner/settles', params })
}

export const settleFlowApi = (id: number): Promise<IResponse<SettleFlowInfo>> => {
  return request.post({ url: `/partner/settles/${id}/settle` })
}

export const cancelFlowApi = (id: number): Promise<IResponse<SettleFlowInfo>> => {
  return request.post({ url: `/partner/settles/${id}/cancel` })
}
