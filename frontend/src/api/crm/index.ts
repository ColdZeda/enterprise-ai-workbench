import request from '@/axios'
import type { PageResult } from '@/api/assistant'

/** 客户（与后端 CustomerOut 对齐） */
export interface CrmCustomerInfo {
  id: number
  customer_name: string
  company_name: string | null
  phone: string | null
  tags: string | null
  grade: string
  grade_label: string
  owner_user_id: number | null
  dept_id: number | null
  is_public: boolean
  contact_time: string | null
  last_follow_time: string | null
  next_follow_time: string | null
  remark: string | null
  created_at: string
}

export interface CrmFollowInfo {
  id: number
  customer_id: number
  user_id: number
  follow_type: string
  follow_type_label: string
  content: string
  next_follow_time: string | null
  created_at: string
}

export interface CrmCustomerDetail extends CrmCustomerInfo {
  follows: CrmFollowInfo[]
}

export interface CrmDailyReport {
  id: number
  user_id: number
  report_date: string
  call_cnt: number
  wechat_add_cnt: number
  intention_cust_cnt: number
  visit_cnt: number
  experience: string | null
  tomorrow_plan: string | null
}

export const GRADE_OPTIONS = [
  { value: 'A', label: 'A 高意向' },
  { value: 'B', label: 'B 潜客' },
  { value: 'C', label: 'C 普通' },
  { value: 'D', label: 'D 沉睡' }
]

export const FOLLOW_TYPE_OPTIONS = [
  { value: 'phone', label: '电话' },
  { value: 'wechat', label: '微信' },
  { value: 'visit', label: '拜访' },
  { value: 'other', label: '其他' }
]

export const listCrmCustomersApi = (
  params: {
    keyword?: string
    grade?: string
    is_public?: boolean
    page?: number
    page_size?: number
  } = {}
): Promise<IResponse<PageResult<CrmCustomerInfo>>> => {
  return request.get({ url: '/crm/customers', params })
}

export const createCrmCustomerApi = (
  data: Record<string, unknown>
): Promise<IResponse<CrmCustomerInfo>> => {
  return request.post({ url: '/crm/customers', data })
}

export const updateCrmCustomerApi = (
  id: number,
  data: Record<string, unknown>
): Promise<IResponse<CrmCustomerInfo>> => {
  return request.put({ url: `/crm/customers/${id}`, data })
}

export const crmCustomerDetailApi = (id: number): Promise<IResponse<CrmCustomerDetail>> => {
  return request.get({ url: `/crm/customers/${id}` })
}

export const releaseCrmCustomerApi = (id: number): Promise<IResponse<{ released: number }>> => {
  return request.post({ url: `/crm/customers/${id}/release` })
}

export const claimCrmCustomersApi = (
  ids: number[]
): Promise<IResponse<{ claimed: number; skipped: number }>> => {
  return request.post({ url: '/crm/customers/claim', data: { ids } })
}

export const createCrmFollowApi = (
  customerId: number,
  data: Record<string, unknown>
): Promise<IResponse<CrmFollowInfo>> => {
  return request.post({ url: `/crm/customers/${customerId}/follows`, data })
}

export const triggerCrmRecycleApi = (): Promise<IResponse<{ recycled: number; days: number }>> => {
  return request.post({ url: '/crm/public/recycle' })
}

export const getCrmDailyApi = (reportDate?: string): Promise<IResponse<CrmDailyPayload>> => {
  return request.get({ url: '/crm/daily', params: reportDate ? { report_date: reportDate } : {} })
}

export const saveCrmDailyApi = (
  data: Record<string, unknown>
): Promise<IResponse<CrmDailyReport>> => {
  return request.put({ url: '/crm/daily', data })
}

export interface CrmDailyPayload {
  report_date: string
  report: CrmDailyReport | null
}

export interface CrmStat {
  mine: number
  by_grade: Record<string, number>
  public: number
}

export const crmStatApi = (): Promise<IResponse<CrmStat>> => {
  return request.get({ url: '/crm/stat' })
}
