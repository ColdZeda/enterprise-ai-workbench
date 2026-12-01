import { InternalAxiosRequestConfig } from './types'
import qs from 'qs'
import { CSRF_COOKIE, CSRF_HEADER, TRANSFORM_REQUEST_DATA } from '@/constants'
import { objToFormData } from '@/utils'

/** 需要 CSRF 令牌的方法：与后端 SAFE_METHODS 互补 */
const UNSAFE_METHODS = ['post', 'put', 'patch', 'delete']

/** 读 cookie（CSRF 令牌是唯一被设计成 JS 可读的 cookie） */
export const readCookie = (name: string): string => {
  if (typeof document === 'undefined') return ''
  const hit = document.cookie.split('; ').find((row) => row.startsWith(`${name}=`))
  return hit ? decodeURIComponent(hit.slice(name.length + 1)) : ''
}

const defaultRequestInterceptors = (config: InternalAxiosRequestConfig) => {
  // 双重提交：cookie 里的令牌原样放进请求头，后端比对两者
  const method = (config.method ?? 'get').toLowerCase()
  if (UNSAFE_METHODS.includes(method)) {
    // prod 时后端会给 cookie 加 `__Host-` 前缀（见 Settings.cookie_prefix），
    // 所以两个名字都要认——只认一个的话，上 HTTPS 部署后所有写请求都会 403。
    const token = readCookie(CSRF_COOKIE) || readCookie(`__Host-${CSRF_COOKIE}`)
    if (token) config.headers.set(CSRF_HEADER, token)
  }

  if (
    config.method === 'post' &&
    config.headers['Content-Type'] === 'application/x-www-form-urlencoded'
  ) {
    config.data = qs.stringify(config.data)
  } else if (
    TRANSFORM_REQUEST_DATA &&
    config.method === 'post' &&
    config.headers['Content-Type'] === 'multipart/form-data' &&
    !(config.data instanceof FormData)
  ) {
    config.data = objToFormData(config.data)
  }

  return config
}

export { defaultRequestInterceptors }
