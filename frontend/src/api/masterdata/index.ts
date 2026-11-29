import request from '@/axios'
import type { PageResult } from '@/api/assistant'

/** 与后端 app/schemas/purchase.py 对齐 */
export interface SupplierInfo {
  id: number
  code: string
  name: string
  contact_name: string | null
  contact_phone: string | null
  address: string | null
  credit_days: number
  status: number
  remark: string | null
  created_at: string
}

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

export const listSuppliersApi = (params: {
  page?: number
  page_size?: number
}): Promise<IResponse<PageResult<SupplierInfo>>> => {
  return request.get({ url: '/md/suppliers', params })
}

export const listItemsApi = (params: {
  page?: number
  page_size?: number
  keyword?: string
  below_safety?: boolean
}): Promise<IResponse<PageResult<ItemInfo>>> => {
  return request.get({ url: '/md/items', params })
}
