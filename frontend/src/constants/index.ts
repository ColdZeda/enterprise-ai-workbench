/**
 * 请求成功状态码（后端信封里的 code 是字符串 "OK"，不是数字 0）
 */
export const SUCCESS_CODE = 'OK'

/**
 * CSRF 请求头名：与后端 app/core/csrf.py 的 _CSRF_HEADER 必须一致
 */
export const CSRF_HEADER = 'X-CSRF-Token'

/**
 * CSRF cookie 名（dev 无 `__Host-` 前缀；与后端 Settings.csrf_cookie_name 一致）
 */
export const CSRF_COOKIE = 'eaw_csrf'

/**
 * 请求contentType
 */
export const CONTENT_TYPE: AxiosContentType = 'application/json'

/**
 * 请求超时时间
 */
export const REQUEST_TIMEOUT = 60000

/**
 * 不重定向白名单
 */
export const NO_REDIRECT_WHITE_LIST = ['/login']

/**
 * 不重置路由白名单
 */
export const NO_RESET_WHITE_LIST = ['Redirect', 'RedirectWrap', 'Login', 'NoFind', 'Root']

/**
 * 表格默认过滤列设置字段
 */
export const DEFAULT_FILTER_COLUMN = ['expand', 'selection']

/**
 * 是否根据headers->content-type自动转换数据格式
 */
export const TRANSFORM_REQUEST_DATA = true

/**
 * 全局图标前缀
 */
export const ICON_PREFIX = 'vi-'
