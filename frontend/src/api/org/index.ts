import request from '@/axios'
import type { PageResult } from '@/api/assistant'

/** 与后端 app/schemas/org.py 的 UserOut 对齐（只取这里用到的字段） */
export interface OrgUserInfo {
  id: number
  username: string
  real_name: string
  dept_id: number | null
  is_super: boolean
  is_partner: boolean
  status: number
}

/**
 * 员工列表。**要 `system:user` 菜单码**——合伙人本人没有这个码，
 * 所以调用方必须能接受 403（退化成"只能给自己登记"）。
 */
export const listOrgUsersApi = (params: {
  page?: number
  page_size?: number
  keyword?: string
}): Promise<IResponse<PageResult<OrgUserInfo>>> => {
  return request.get({ url: '/org/users', params })
}
