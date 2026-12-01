import request from '@/axios'
import type { PageResult } from '@/api/assistant'

/** 知识库文档（与后端 DocumentOut 对齐） */
export interface KbDocumentInfo {
  id: number
  title: string
  category: string
  category_label: string
  source_name: string
  content_type: string
  file_size: number
  vector_status: number
  vector_error: string | null
  chunk_count: number
  perm_scope: string
  perm_targets: number[]
  version: number
  is_current: boolean
  created_at: string
}

export interface KbChunkInfo {
  id: number
  ordinal: number
  section_path: string
  text: string
  embedding_model: string
  embedded: boolean
}

export interface KbDocumentDetail extends KbDocumentInfo {
  chunks: KbChunkInfo[]
}

export interface KbHit {
  chunk_id: number
  doc_id: number
  doc_title: string
  section_path: string
  text: string
  score: number
}

export interface KbAnswer {
  question: string
  answer: string | null
  rejected: boolean
  reason: string | null
  degraded: string[]
  hits: KbHit[]
  threshold: number
}

export const KB_CATEGORY_OPTIONS = [
  { value: 'policy', label: '制度' },
  { value: 'flow', label: '流程' },
  { value: 'master', label: '主数据' },
  { value: 'manual', label: '手册' },
  { value: 'other', label: '其他' }
]

/** 0 待向量化（含重灌中）/ 1 完成 / 2 失败 / 3 未启用（档位是 off，从没算过）—— 与后端 kb.py 一致 */
export const KB_VECTOR_STATUS_LABEL: Record<number, string> = {
  0: '待向量化',
  1: '已入库',
  2: '向量化失败',
  3: '未启用'
}

export const KB_DEGRADED_LABEL: Record<string, string> = {
  no_provider: '没有配置向量模型，已退为关键词检索',
  vector_failed: '向量检索失败，已退为关键词检索',
  rerank_failed: '精排不可用，本次只列候选、不判拒',
  no_reranker: '未启用精排，本次只列候选、不判拒',
  provider_mismatch: '现有向量由别的向量模型生成，需要重灌'
}

export const KB_REJECT_LABEL: Record<string, string> = {
  no_hits: '知识库里没有找到相关内容',
  low_score: '找到的内容与问题相关度不够，已拒答',
  no_provider: '当前无法向量检索，关键词也没匹配到',
  rerank_unavailable: '精排不可用，判断不了相关度，只列出候选',
  no_reranker: '没有启用精排，判断不了相关度，只列出候选',
  provider_mismatch: '现有一批向量是别的模型算的，请在文档管理里重灌后再问'
}

export interface KbUploadResult {
  document: KbDocumentInfo
  created_new_version: boolean
}

export interface KbVersionInfo {
  id: number
  version: number
  is_current: boolean
  chunk_count: number
  vector_status: number
  created_at: string
}

export const listKbDocumentsApi = (
  params: { page?: number; page_size?: number } = {}
): Promise<IResponse<PageResult<KbDocumentInfo>>> => {
  return request.get({ url: '/kb/documents', params })
}

export const kbDocumentDetailApi = (id: number): Promise<IResponse<KbDocumentDetail>> => {
  return request.get({ url: `/kb/documents/${id}` })
}

export const uploadKbDocumentApi = (form: FormData): Promise<IResponse<KbUploadResult>> => {
  return request.post({ url: '/kb/documents', data: form })
}

export const reindexKbDocumentApi = (id: number): Promise<IResponse<unknown>> => {
  return request.post({ url: `/kb/documents/${id}/reindex` })
}

/** 全部重灌：同步执行，跑完才返回（切档之后用） */
export interface KbReembedResult {
  total: number
  done: number
  failed: number
  /** 3 = 未启用（档位 off），与"失败"分开报 */
  disabled: number
  pending: number
  elapsed_ms: number
}

export const reembedAllKbApi = (): Promise<IResponse<KbReembedResult>> => {
  return request.post({ url: '/kb/documents/reembed-all' })
}

export const listKbVersionsApi = (id: number): Promise<IResponse<KbVersionInfo[]>> => {
  return request.get({ url: `/kb/documents/${id}/versions` })
}

export const restoreKbVersionApi = (id: number): Promise<IResponse<KbDocumentInfo>> => {
  return request.post({ url: `/kb/documents/${id}/restore` })
}

export const askKbApi = (question: string): Promise<IResponse<KbAnswer>> => {
  return request.post({ url: '/kb/ask', data: { question } })
}

/** 问答历史：`hits` 里没有原文，只有定位信息（按 chunk_id 回查切片） */
export interface KbHistory {
  id: number
  question: string
  answer: string | null
  rejected: boolean
  reason: string | null
  threshold: number | null
  hits: { chunk_id: number; doc_id: number; title: string; section_path: string; score: number }[]
  hit_count: number
  provider: string | null
  fallback_reason: string | null
  cost_ms: number
  created_at: string
}

export const listKbHistoryApi = (params: {
  page?: number
  page_size?: number
}): Promise<IResponse<PageResult<KbHistory>>> => {
  return request.get({ url: '/kb/history', params })
}
