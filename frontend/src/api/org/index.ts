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

/* ==========================================================================
 * 期四补丁 E：组织管理三页要用的完整接口（部门 / 角色 / 员工）。
 * 上面那两处是合伙人页在用的窄版本，保留不动。
 * ========================================================================== */

export type DataScope = 1 | 2 | 3

export const DATA_SCOPE_OPTIONS: { value: DataScope; label: string }[] = [
  { value: 1, label: '仅本人' },
  { value: 2, label: '本部门' },
  { value: 3, label: '全企业' }
]

export function dataScopeLabel(scope: number): string {
  return DATA_SCOPE_OPTIONS.find((item) => item.value === scope)?.label ?? `未知(${scope})`
}

/* ------------------------------- 部门 ------------------------------- */

export interface DeptInfo {
  id: number
  name: string
  code: string
  parent_id: number | null
  sort_order: number
  leader_id: number | null
  status: number
  remark: string | null
  created_at: string
}

export interface DeptPayload {
  name: string
  code: string
  parent_id?: number | null
  sort_order?: number
  status?: number
  remark?: string | null
}

export const listDeptsApi = (): Promise<IResponse<DeptInfo[]>> =>
  request.get({ url: '/org/depts' })

export const createDeptApi = (data: DeptPayload): Promise<IResponse<DeptInfo>> =>
  request.post({ url: '/org/depts', data })

export const updateDeptApi = (
  id: number,
  data: Partial<DeptPayload>
): Promise<IResponse<DeptInfo>> => request.put({ url: `/org/depts/${id}`, data })

export const deleteDeptApi = (id: number): Promise<IResponse<unknown>> =>
  request.delete({ url: `/org/depts/${id}` })

/* ------------------------------- 角色 ------------------------------- */

export interface RoleInfo {
  id: number
  name: string
  code: string
  menu_codes: string[]
  data_scope: number
  is_builtin: boolean
  status: number
  remark: string | null
  created_at: string
}

export interface RolePayload {
  name: string
  code: string
  menu_codes: string[]
  data_scope: DataScope
  status?: number
  remark?: string | null
}

export interface MenuCodeInfo {
  code: string
  label: string
}

export const listRolesApi = (): Promise<IResponse<RoleInfo[]>> => request.get({ url: '/org/roles' })

export const listMenuCodesApi = (): Promise<IResponse<MenuCodeInfo[]>> =>
  request.get({ url: '/org/menus' })

export const createRoleApi = (data: RolePayload): Promise<IResponse<RoleInfo>> =>
  request.post({ url: '/org/roles', data })

export const updateRoleApi = (
  id: number,
  data: Partial<Omit<RolePayload, 'code'>>
): Promise<IResponse<RoleInfo>> => request.put({ url: `/org/roles/${id}`, data })

export const deleteRoleApi = (id: number): Promise<IResponse<unknown>> =>
  request.delete({ url: `/org/roles/${id}` })

/* ------------------------------- 员工 ------------------------------- */

export interface UserInfo {
  id: number
  username: string
  real_name: string
  dept_id: number | null
  role_ids: number[]
  phone: string | null
  email: string | null
  is_super: boolean
  is_partner: boolean
  status: number
  last_login_at: string | null
  created_at: string
}

export interface UserPayload {
  username: string
  password?: string
  real_name: string
  dept_id?: number | null
  role_ids?: number[]
  phone?: string | null
  email?: string | null
  is_partner?: boolean
  status?: number
  remark?: string | null
}

export const listUsersApi = (params: {
  page?: number
  page_size?: number
  keyword?: string
  dept_id?: number | null
  status?: number | null
}): Promise<IResponse<PageResult<UserInfo>>> => request.get({ url: '/org/users', params })

export const createUserApi = (data: UserPayload): Promise<IResponse<UserInfo>> =>
  request.post({ url: '/org/users', data })

export const updateUserApi = (
  id: number,
  data: Partial<Omit<UserPayload, 'username' | 'password'>>
): Promise<IResponse<UserInfo>> => request.put({ url: `/org/users/${id}`, data })

/** 口令由**管理员自己输入**，后端不生成随机串回显（D-030） */
export const resetUserPasswordApi = (
  id: number,
  newPassword: string
): Promise<IResponse<{ relogin_required: boolean }>> =>
  request.post({ url: `/org/users/${id}/reset-password`, data: { new_password: newPassword } })

export const deleteUserApi = (id: number): Promise<IResponse<unknown>> =>
  request.delete({ url: `/org/users/${id}` })
