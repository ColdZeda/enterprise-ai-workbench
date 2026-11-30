import request from '@/axios'
import type { PageResult } from '@/api/assistant'

/** 与后端 app/schemas/risk.py 对齐 */
export interface RiskInfo {
  id: number
  source: string
  source_label: string
  biz_type: string
  biz_id: number
  biz_no: string | null
  level: string
  level_label: string
  title: string
  detail: string
  owner_user_id: number | null
  status: string
  status_label: string
  handled_by: number | null
  handled_at: string | null
  created_at: string
}

export interface ScanResult {
  found: number
  created: number
  existing: number
  closed: number
}

/** 与 models/risk.py 的 source 常量一一对应 */
export const RISK_SOURCE_OPTIONS = [
  { value: 'stock_low', label: '库存低于安全线' },
  { value: 'payable_overdue', label: '应付逾期未付' },
  { value: 'follow_idle', label: '客户长期未跟进' },
  { value: 'so_stale', label: '订单确认后未出库' },
  { value: 'wo_overdue', label: '工单超期未完工' }
]

export const RISK_STATUS_OPTIONS = [
  { value: 'open', label: '待处置' },
  { value: 'handled', label: '已处置' },
  { value: 'ignored', label: '已忽略' }
]

export const LEVEL_TAG: Record<string, 'danger' | 'warning' | 'info'> = {
  high: 'danger',
  medium: 'warning',
  low: 'info'
}

export const listRisksApi = (params: {
  status?: string
  source?: string
  page?: number
  page_size?: number
}): Promise<IResponse<PageResult<RiskInfo>>> => {
  return request.get({ url: '/risk/list', params })
}

export const openRiskCountApi = (): Promise<IResponse<{ open: number }>> => {
  return request.get({ url: '/risk/open-count' })
}

export const scanRiskApi = (): Promise<IResponse<ScanResult>> => {
  return request.post({ url: '/risk/scan' })
}

export const handleRiskApi = (id: number, status: string): Promise<IResponse<RiskInfo>> => {
  return request.post({ url: `/risk/${id}/handle`, data: { status } })
}
