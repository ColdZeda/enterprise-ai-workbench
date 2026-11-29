import request from '@/axios'
import type { PageResult } from '@/api/assistant'

/** 应付（与后端 PayableOut 对齐） */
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

export const PAYABLE_STATUS_LABEL: Record<string, string> = {
  unpaid: '未付',
  partial: '部分付款',
  paid: '已付清',
  void: '已作废'
}

export const listPayablesApi = (params: {
  status?: string
  page?: number
  page_size?: number
}): Promise<IResponse<PageResult<PayableInfo>>> => {
  return request.get({ url: '/fin/payables', params })
}
