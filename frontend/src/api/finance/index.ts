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
  partially_paid: '部分付款',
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

export interface PaymentInfo {
  id: number
  payable_id: number
  amount: number | string
  paid_at: string
  idempotency_key: string
  status: string
  remark: string | null
  created_at: string
}

export interface PayResult {
  payment: PaymentInfo
  payable_id: number
  payable_amount: number | string
  paid_amount: number | string
  outstanding: number | string
  payable_status: string
  /** true = 这次是幂等重放，没有新入账 */
  replayed: boolean
}

/**
 * 付一笔。**必须带幂等键**：同一个 key 重复提交只入账一次，
 * 第二次返回原付款单并标 `replayed=true`。
 */
export const payPayableApi = (
  payableId: number,
  data: { amount: number | string; idempotency_key: string; remark?: string }
): Promise<IResponse<PayResult>> => {
  return request.post({ url: `/fin/payables/${payableId}/payments`, data })
}

export const listPaymentsApi = (payableId: number): Promise<IResponse<PaymentInfo[]>> => {
  return request.get({ url: `/fin/payables/${payableId}/payments` })
}
