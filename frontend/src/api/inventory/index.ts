import request from '@/axios'
import type { PageResult } from '@/api/assistant'
import type { ItemInfo } from '@/api/masterdata'

export type { ItemInfo }

/** 库存流水（与后端 MovementOut 对齐） */
export interface MovementInfo {
  id: number
  item_id: number
  type: string
  qty: number | string
  before_qty: number | string
  after_qty: number | string
  ref_type: string | null
  ref_id: number | null
  remark: string | null
  created_at: string
}

/** 低于安全线的物料 */
export const getLowStockApi = (): Promise<IResponse<ItemInfo[]>> => {
  return request.get({ url: '/inv/low-stock' })
}

export const listMovementsApi = (params: {
  item_id?: number
  page?: number
  page_size?: number
}): Promise<IResponse<PageResult<MovementInfo>>> => {
  return request.get({ url: '/inv/movements', params })
}
