import request from '@/axios'
import type { PageResult } from '@/api/assistant'

/** 物料（与后端 ItemOut 对齐；金额字段后端用 Decimal，序列化成数字） */
export interface ItemInfo {
  id: number
  code: string
  name: string
  spec: string | null
  unit: string
  category: string | null
  stock_num: number | string
  safety_stock: number | string
  purchase_price: number | string
  status: number
  remark: string | null
  created_at: string
}

export interface PayableInfo {
  id: number
  supplier_id: number
  source_receipt_id: number
  amount: number | string
  paid_amount: number | string
  due_date: string
  status: string
  remark: string | null
  created_at: string
}

export interface RequestItemInfo {
  id: number
  line_no: number
  item_id: number
  qty: number | string
  unit_price: number | string
  amount: number | string
  remark: string | null
}

export interface PurchaseRequestInfo {
  id: number
  no: string
  dept_id: number | null
  applicant_id: number
  supplier_id: number
  approval_status: string
  receipt_status: string
  total_amount: number | string
  need_second_level: boolean
  version: number
  reason: string | null
  remark: string | null
  source_draft_id: number | null
  submitted_at: string | null
  approved_at: string | null
  cancelled_at: string | null
  created_at: string
  items: RequestItemInfo[]
}

/** 低于安全线的物料：工作台「该补货了」卡片 */
export const getLowStockApi = (): Promise<IResponse<ItemInfo[]>> => {
  return request.get({ url: '/inv/low-stock' })
}

export const listPayablesApi = (params: {
  status?: string
  page?: number
  page_size?: number
}): Promise<IResponse<PageResult<PayableInfo>>> => {
  return request.get({ url: '/fin/payables', params })
}

export const listRequestsApi = (params: {
  approval_status?: string
  page?: number
  page_size?: number
}): Promise<IResponse<PageResult<PurchaseRequestInfo>>> => {
  return request.get({ url: '/purchase/requests', params })
}
