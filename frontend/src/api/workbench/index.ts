import request from '@/axios'
import type { PageResult } from '@/api/assistant'
import type { ItemInfo } from '@/api/masterdata'

export type { ItemInfo }

/** 应付（与后端 PayableOut 对齐；金额后端用 Decimal，序列化成数字） */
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
