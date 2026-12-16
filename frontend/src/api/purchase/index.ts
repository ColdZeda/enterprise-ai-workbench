import request from '@/axios'
import type { PageResult } from '@/api/assistant'

/** 三轴状态之一：审批状态（与后端 app/models/purchase.py 的 APPROVAL_* 一致） */
export type ApprovalStatus = 'draft' | 'pending' | 'approved' | 'rejected' | 'cancelled'
export type ReceiptStatus = 'none' | 'partial' | 'full'

export interface RequestItem {
  id: number
  line_no: number
  item_id: number
  qty: number | string
  unit_price: number | string
  amount: number | string
  remark: string | null
}

export interface PurchaseRequest {
  id: number
  no: string
  dept_id: number | null
  applicant_id: number
  supplier_id: number
  /** 接口只读带回的供应商名；不依赖供应商主数据下拉 */
  supplier_name: string | null
  approval_status: ApprovalStatus
  receipt_status: ReceiptStatus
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
  items: RequestItem[]
}

export interface RequestLineInput {
  item_id: number
  qty: number | string
  unit_price?: number | string | null
  remark?: string | null
}

export interface CreateRequestInput {
  supplier_id: number
  dept_id?: number | null
  reason?: string | null
  remark?: string | null
  items: RequestLineInput[]
}

export const listRequestsApi = (params: {
  approval_status?: string
  page?: number
  page_size?: number
}): Promise<IResponse<PageResult<PurchaseRequest>>> => {
  return request.get({ url: '/purchase/requests', params })
}

/** 待收货申请（仓库视角）：只要 inv:stock，全企业已通过且未收满；行里带 items 与 supplier_name */
export const listPendingReceiptsApi = (params: {
  page?: number
  page_size?: number
}): Promise<IResponse<PageResult<PurchaseRequest>>> => {
  return request.get({ url: '/purchase/receipts/pending', params })
}

export const getRequestApi = (id: number): Promise<IResponse<PurchaseRequest>> => {
  return request.get({ url: `/purchase/requests/${id}` })
}

export const createRequestApi = (data: CreateRequestInput): Promise<IResponse<PurchaseRequest>> => {
  return request.post({ url: '/purchase/requests', data })
}

export const updateRequestApi = (
  id: number,
  data: Partial<CreateRequestInput> & { version: number }
): Promise<IResponse<PurchaseRequest>> => {
  return request.put({ url: `/purchase/requests/${id}`, data })
}

export const deleteRequestApi = (id: number): Promise<IResponse<unknown>> => {
  return request.delete({ url: `/purchase/requests/${id}` })
}

/** 所有流程动作都带 version：服务端乐观锁，冲突 409，不静默覆盖 */
const act = (
  id: number,
  action: string,
  data: { version: number; comment?: string }
): Promise<IResponse<PurchaseRequest>> => {
  return request.post({ url: `/purchase/requests/${id}/${action}`, data })
}

export const submitRequestApi = (id: number, version: number) => act(id, 'submit', { version })
export const cancelRequestApi = (id: number, version: number, comment?: string) =>
  act(id, 'cancel', { version, comment })
export const reopenRequestApi = (id: number, version: number) => act(id, 'reopen', { version })
export const approveRequestApi = (
  id: number,
  version: number,
  comment?: string
): Promise<IResponse<PurchaseRequest>> => act(id, 'approve', { version, comment })
export const rejectRequestApi = (
  id: number,
  version: number,
  comment?: string
): Promise<IResponse<PurchaseRequest>> => act(id, 'reject', { version, comment })

// ------------------------------------------------------------------ 收货

export interface ReceiptItem {
  id: number
  request_item_id: number
  item_id: number
  qty: number | string
  unit_cost: number | string
  amount: number | string
}

export interface Receipt {
  id: number
  receipt_no: string
  request_id: number
  supplier_name: string | null
  status: string
  received_at: string
  received_by: number
  reversed_at: string | null
  remark: string | null
  items?: ReceiptItem[]
}

export const listReceiptsApi = (params: {
  request_id?: number
  page?: number
  page_size?: number
}): Promise<IResponse<PageResult<Receipt>>> => {
  return request.get({ url: '/purchase/receipts', params })
}

export const getReceiptApi = (id: number): Promise<IResponse<Receipt>> => {
  return request.get({ url: `/purchase/receipts/${id}` })
}

/**
 * 整单收货：不传任何参数。防重复靠服务端三层（行锁 + 部分唯一索引 + 流水唯一），
 * 前端拿到的 409 就是"已经收过了"。
 */
export const receiveRequestApi = (requestId: number): Promise<IResponse<Receipt>> => {
  return request.post({ url: `/purchase/requests/${requestId}/receive` })
}

/** 撤销收货：三条件（未付款、未产生后续、流水可逆）由服务端判，不满足就 409 */
export const reverseReceiptApi = (receiptId: number): Promise<IResponse<Receipt>> => {
  return request.post({ url: `/purchase/receipts/${receiptId}/reverse` })
}
