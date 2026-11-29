import axios, { AxiosError } from 'axios'
import { defaultRequestInterceptors } from './config'

import { AxiosInstance, InternalAxiosRequestConfig, RequestConfig, AxiosResponse } from './types'
import { ElMessage } from 'element-plus'
import { REQUEST_TIMEOUT, SUCCESS_CODE } from '@/constants'

export const PATH_URL = import.meta.env.VITE_API_BASE_PATH

const abortControllerMap: Map<string, AbortController> = new Map()

const axiosInstance: AxiosInstance = axios.create({
  timeout: REQUEST_TIMEOUT,
  baseURL: PATH_URL,
  // 登录态在 httpOnly cookie 里，必须带上凭据
  withCredentials: true
})

/** 从后端错误信封里取人能看懂的话，取不到再退回 axios 自己的文案 */
const pickErrorMessage = (error: AxiosError): string => {
  const body = error.response?.data as { message?: string } | undefined
  if (body && typeof body.message === 'string' && body.message) return body.message
  if (error.code === 'ECONNABORTED') return '请求超时，请重试'
  if (!error.response) return '网络异常，请检查后端服务是否在运行'
  return error.message
}

axiosInstance.interceptors.request.use((res: InternalAxiosRequestConfig) => {
  const controller = new AbortController()
  const url = res.url || ''
  res.signal = controller.signal
  abortControllerMap.set(url, controller)
  return res
})

axiosInstance.interceptors.request.use(defaultRequestInterceptors)

axiosInstance.interceptors.response.use(
  (res: AxiosResponse) => {
    abortControllerMap.delete(res.config.url || '')

    // 文件流直接过，不拆信封
    if (res.config.responseType === 'blob') return res

    const body = res.data as IResponse | undefined
    if (body && body.code === SUCCESS_CODE) {
      // 只把信封交给上层，上层拿到的就是 { code, message, data, trace_id }
      return body as unknown as AxiosResponse
    }

    const message = body?.message || '请求失败'
    ElMessage.error(message)
    return Promise.reject(new Error(message))
  },
  async (error: AxiosError) => {
    abortControllerMap.delete(error.config?.url || '')
    const status = error.response?.status
    const message = pickErrorMessage(error)

    if (status === 401) {
      // 会话失效：本地状态清掉，回登录页。动态导入避免 store ↔ axios 循环依赖
      const { useUserStoreWithOut } = await import('@/store/modules/user')
      useUserStoreWithOut().logout()
      ElMessage.error('登录状态已失效，请重新登录')
      return Promise.reject(error)
    }

    ElMessage.error(message)
    return Promise.reject(error)
  }
)

const service = {
  request: (config: RequestConfig) => {
    return new Promise((resolve, reject) => {
      if (config.interceptors?.requestInterceptors) {
        config = config.interceptors.requestInterceptors(config as never)
      }

      axiosInstance
        .request(config)
        .then((res) => {
          resolve(res)
        })
        .catch((err: unknown) => {
          reject(err)
        })
    })
  },
  cancelRequest: (url: string | string[]) => {
    const urlList = Array.isArray(url) ? url : [url]
    for (const _url of urlList) {
      abortControllerMap.get(_url)?.abort()
      abortControllerMap.delete(_url)
    }
  },
  cancelAllRequest() {
    for (const [, controller] of abortControllerMap) {
      controller.abort()
    }
    abortControllerMap.clear()
  }
}

export default service
