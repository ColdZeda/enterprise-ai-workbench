import request from '@/axios'
import type { PageResult } from '@/api/assistant'

export interface SalesOrderInfo {
  id: number
  no: string
  customer_id: number
  customer_name: string
  total_amount: number | string
  status: string
  status_label: string
  owner_user_id: number
  dept_id: number | null
  delivery_date: string | null
  shipped_at: string | null
  remark: string | null
  created_at: string
}

export interface SalesOrderItem {
  id: number
  item_id: number
  item_name: string
  qty: number | string
  unit_price: number | string
  amount: number | string
}

export interface SalesOrderDetail extends SalesOrderInfo {
  items: SalesOrderItem[]
}

export interface BusinessReport {
  day: string
  orders: number
  order_amount: number | string
  shipped: number
  shipped_amount: number | string
  pending_ship: number
  low_stock: number
  list: SalesOrderInfo[]
}

export const ORDER_STATUS_OPTIONS = [
  { value: 'draft', label: '草稿' },
  { value: 'confirmed', label: '已确认' },
  { value: 'shipped', label: '已出库' },
  { value: 'cancelled', label: '已取消' }
]

export const listSalesOrdersApi = (params: {
  status?: string
  keyword?: string
  page?: number
  page_size?: number
}): Promise<IResponse<PageResult<SalesOrderInfo>>> => {
  return request.get({ url: '/so/orders', params })
}

export const listPendingShipApi = (params: {
  page?: number
  page_size?: number
}): Promise<IResponse<PageResult<SalesOrderInfo>>> => {
  return request.get({ url: '/so/orders/pending-ship', params })
}

export const salesOrderDetailApi = (id: number): Promise<IResponse<SalesOrderDetail>> => {
  return request.get({ url: `/so/orders/${id}` })
}

export const createSalesOrderApi = (
  data: Record<string, unknown>
): Promise<IResponse<SalesOrderInfo>> => {
  return request.post({ url: '/so/orders', data })
}

export const confirmSalesOrderApi = (id: number): Promise<IResponse<SalesOrderInfo>> => {
  return request.post({ url: `/so/orders/${id}/confirm` })
}

export const shipSalesOrderApi = (
  id: number
): Promise<IResponse<{ no: string; status: string; movements: number }>> => {
  return request.post({ url: `/so/orders/${id}/ship` })
}

export const cancelSalesOrderApi = (id: number): Promise<IResponse<SalesOrderInfo>> => {
  return request.post({ url: `/so/orders/${id}/cancel` })
}

export const businessReportApi = (day?: string): Promise<IResponse<BusinessReport>> => {
  return request.get({ url: '/so/report', params: day ? { day } : {} })
}
