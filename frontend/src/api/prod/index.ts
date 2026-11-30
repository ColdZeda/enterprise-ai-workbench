import request from '@/axios'
import type { PageResult } from '@/api/assistant'

/** 与后端 app/schemas/prod.py 对齐 */
export interface WorkOrderInfo {
  id: number
  no: string
  order_id: number | null
  item_id: number
  item_name: string
  produce_num: number | string
  finish_num: number | string
  status: string
  status_label: string
  plan_finish_date: string | null
  finished_at: string | null
  owner_user_id: number
  dept_id: number | null
  remark: string | null
  created_at: string
}

/** 状态值照抄 models/prod.py 的 CHECK 约束，别按语感写（AGENTS §6 #1） */
export const WORK_ORDER_STATUS_OPTIONS = [
  { value: 'pending', label: '待排产' },
  { value: 'in_progress', label: '生产中' },
  { value: 'done', label: '已完工' },
  { value: 'cancelled', label: '已取消' }
]

export const listWorkOrdersApi = (params: {
  status?: string
  keyword?: string
  page?: number
  page_size?: number
}): Promise<IResponse<PageResult<WorkOrderInfo>>> => {
  return request.get({ url: '/prod/work-orders', params })
}

export const createWorkOrderApi = (
  data: Record<string, unknown>
): Promise<IResponse<WorkOrderInfo>> => {
  return request.post({ url: '/prod/work-orders', data })
}

export const startWorkOrderApi = (id: number): Promise<IResponse<WorkOrderInfo>> => {
  return request.post({ url: `/prod/work-orders/${id}/start` })
}

export const completeWorkOrderApi = (
  id: number,
  qty?: string
): Promise<
  IResponse<{ no: string; status: string; qty: string; item_id: number; item_name: string }>
> => {
  // 留空 = 入库剩余全部
  return request.post({ url: `/prod/work-orders/${id}/complete`, data: qty ? { qty } : {} })
}

export const cancelWorkOrderApi = (id: number): Promise<IResponse<WorkOrderInfo>> => {
  return request.post({ url: `/prod/work-orders/${id}/cancel` })
}
