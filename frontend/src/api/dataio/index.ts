import request from '@/axios'

/** 与后端 `app/services/data_io.py` 的 KIND_* 对齐 */
export type DataIoKind = 'customer' | 'item'

/** 与后端 `app/schemas/data_io.py` 对齐 */
export interface ImportRowError {
  row: number
  column: string
  message: string
}

export interface ImportResult {
  kind: string
  total: number
  imported: number
  /** 出错行数（可能大于 errors.length：后端只回前 50 条明细） */
  error_count: number
  errors: ImportRowError[]
}

/** 文件流（blob）走的是原始 AxiosResponse，不套信封，见 `axios/service.ts` */
export interface BlobResponse {
  data: Blob
  headers: Record<string, string>
}

export interface ExportParams {
  keyword?: string
  grade?: string
  below_safety?: boolean
}

export const downloadTemplateApi = (kind: DataIoKind): Promise<BlobResponse> => {
  return request.get({
    url: `/io/templates/${kind}`,
    responseType: 'blob'
  }) as unknown as Promise<BlobResponse>
}

export const exportCsvApi = (kind: DataIoKind, params?: ExportParams): Promise<BlobResponse> => {
  return request.get({
    url: `/io/exports/${kind}`,
    params,
    responseType: 'blob'
  }) as unknown as Promise<BlobResponse>
}

/** FormData 交给 axios 自己定 boundary（和知识库上传同一个路子） */
export const importCsvApi = (kind: DataIoKind, file: File): Promise<IResponse<ImportResult>> => {
  const form = new FormData()
  form.append('file', file)
  return request.post({ url: `/io/imports/${kind}`, data: form })
}
