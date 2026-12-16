import request from '@/axios'

/** 与后端 app/schemas/auth.py 的 UserProfile 对齐 */
export interface UserProfile {
  id: number
  username: string
  real_name: string
  dept_id: number | null
  is_super: boolean
  phone: string | null
  email: string | null
  /** 角色中文名（个人中心「所属角色」显示用） */
  role_names: string[]
}

export interface LoginResult {
  user: UserProfile
  menu_codes: string[]
  data_scope: number
  csrf_token: string
}

export interface MeResult {
  user: UserProfile
  menu_codes: string[]
  data_scope: number
}

export interface LoginParams {
  username: string
  password: string
}

/**
 * 登录：令牌只落在 httpOnly cookie 里，响应体里没有 token。
 * 返回的 csrf_token 用来在 cookie 被清掉时兜底，不参与鉴权。
 */
export const loginApi = (data: LoginParams): Promise<IResponse<LoginResult>> => {
  return request.post({ url: '/auth/login', data })
}

export const logoutApi = (): Promise<IResponse<unknown>> => {
  return request.post({ url: '/auth/logout' })
}

export const getMeApi = (): Promise<IResponse<MeResult>> => {
  return request.get({ url: '/auth/me' })
}

export const refreshCsrfApi = (): Promise<IResponse<{ csrf_token: string }>> => {
  return request.post({ url: '/auth/csrf' })
}

export const changePasswordApi = (data: {
  old_password: string
  new_password: string
}): Promise<IResponse<{ relogin_required: boolean }>> => {
  return request.post({ url: '/auth/change-password', data })
}
