import request from '@/axios'
import type { PageResult } from '@/api/assistant'

/** 与后端 app/schemas/notice.py 对齐 */
export interface NoticeInfo {
  id: number
  receive_user_id: number
  title: string
  content: string
  biz_type: string | null
  biz_type_label: string
  biz_id: number | null
  is_read: number
  created_at: string
}

export const listNoticesApi = (params: {
  is_read?: number
  page?: number
  page_size?: number
}): Promise<IResponse<PageResult<NoticeInfo>>> => {
  return request.get({ url: '/notice/list', params })
}

export const unreadCountApi = (): Promise<IResponse<{ unread: number }>> => {
  return request.get({ url: '/notice/unread-count' })
}

export const readNoticeApi = (id: number): Promise<IResponse<{ changed: boolean }>> => {
  return request.post({ url: `/notice/${id}/read` })
}

export const readAllNoticesApi = (): Promise<IResponse<{ changed: number }>> => {
  return request.post({ url: '/notice/read-all' })
}
