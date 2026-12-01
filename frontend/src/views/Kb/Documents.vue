<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  ElButton,
  ElDialog,
  ElDrawer,
  ElForm,
  ElFormItem,
  ElInput,
  ElMessage,
  ElMessageBox,
  ElOption,
  ElPagination,
  ElSelect,
  ElTable,
  ElTableColumn,
  ElTag,
  ElUpload
} from 'element-plus'
import type { UploadFile } from 'element-plus'

import {
  KB_CATEGORY_OPTIONS,
  KB_VECTOR_STATUS_LABEL,
  kbDocumentDetailApi,
  listKbDocumentsApi,
  listKbVersionsApi,
  reembedAllKbApi,
  reindexKbDocumentApi,
  restoreKbVersionApi,
  uploadKbDocumentApi
} from '@/api/kb'
import type { KbDocumentDetail, KbDocumentInfo, KbVersionInfo } from '@/api/kb'

const loading = ref(false)
/** 全部重灌是同步接口：跑的时候把整页按钮置灰，避免连点两次 */
const reembedding = ref(false)
const rows = ref<KbDocumentInfo[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)

const detailVisible = ref(false)
const detail = ref<KbDocumentDetail | null>(null)
const detailLoading = ref(false)
const versions = ref<KbVersionInfo[]>([])

const uploadVisible = ref(false)
const uploading = ref(false)
const form = ref({ title: '', category: 'policy', perm_scope: 'all' })
const pickedFile = ref<File | null>(null)

async function loadList() {
  loading.value = true
  try {
    const res = await listKbDocumentsApi({ page: page.value, page_size: pageSize.value })
    rows.value = res.data?.items ?? []
    total.value = res.data?.total ?? 0
  } finally {
    loading.value = false
  }
}

function statusType(status: number) {
  if (status === 1) return 'success'
  if (status === 2) return 'danger'
  return 'info'
}

function onFileChange(file: UploadFile) {
  pickedFile.value = (file.raw as File) ?? null
  if (!form.value.title && file.name) {
    form.value.title = file.name.replace(/\.[^.]+$/, '')
  }
}

async function submitUpload() {
  if (!pickedFile.value) {
    ElMessage.warning('请先选择文件')
    return
  }
  const body = new FormData()
  body.append('file', pickedFile.value)
  body.append('title', form.value.title)
  body.append('category', form.value.category)
  body.append('perm_scope', form.value.perm_scope)

  uploading.value = true
  try {
    const res = await uploadKbDocumentApi(body)
    const payload = res.data
    const data = payload?.document
    if (payload?.created_new_version === false) {
      ElMessage.info('内容没有变化，未生成新版本')
    } else if (data?.vector_status === 2) {
      ElMessage.warning(`文档已入库，但向量化失败：${data.vector_error ?? '未知原因'}`)
    } else {
      ElMessage.success(`已入库 v${data?.version ?? 1}，切出 ${data?.chunk_count ?? 0} 块`)
    }
    uploadVisible.value = false
    form.value = { title: '', category: 'policy', perm_scope: 'all' }
    pickedFile.value = null
    page.value = 1
    await loadList()
  } finally {
    uploading.value = false
  }
}

async function openDetail(row: KbDocumentInfo) {
  detailVisible.value = true
  detailLoading.value = true
  detail.value = null
  versions.value = []
  try {
    const res = await kbDocumentDetailApi(row.id)
    detail.value = res.data ?? null
    const versionRes = await listKbVersionsApi(row.id)
    versions.value = versionRes.data ?? []
  } finally {
    detailLoading.value = false
  }
}

async function restoreVersion(version: KbVersionInfo) {
  const res = await restoreKbVersionApi(version.id)
  const restored = res.data
  ElMessage.success(`已回滚到 v${restored?.version ?? version.version}`)
  detailVisible.value = false
  await loadList()
}

async function reindex(row: KbDocumentInfo) {
  const res = await reindexKbDocumentApi(row.id)
  const payload = res.data as { reindexed?: boolean } | null
  if (payload?.reindexed) ElMessage.success('已重新向量化')
  else ElMessage.warning('未能向量化，请看状态列的原因（多半是向量档没开）')
  await loadList()
}

/**
 * 全部重灌：**同步接口**，跑完才返回。
 * 确认框必须写清三件事——多少篇、大概多久、期间检索不到，否则用户点完只会觉得卡住了。
 */
async function reembedAll() {
  const hint =
    total.value > 20
      ? `当前共 ${total.value} 篇，超过 20 篇建议按分类分批重灌（一次请求要跑完，太久会被网关断开）`
      : `当前共 ${total.value} 篇`
  try {
    await ElMessageBox.confirm(
      `${hint}。重灌逐篇串行执行，本机实测 6 篇约 30 秒（每篇几秒）；期间这些文档的旧向量不再参与检索（新旧向量不混用）。现在开始？`,
      '全部重灌向量',
      { type: 'warning', confirmButtonText: '开始重灌', cancelButtonText: '先不重灌' }
    )
  } catch {
    return
  }

  reembedding.value = true
  try {
    const res = await reembedAllKbApi()
    const result = res.data
    if (!result) return
    const seconds = (result.elapsed_ms / 1000).toFixed(1)
    if (result.disabled) {
      ElMessage.warning(
        `${result.disabled} 篇未启用向量（档位是 off），已完成的 ${result.done} 篇没动；用时 ${seconds}s`
      )
    } else if (result.failed) {
      ElMessage.warning(
        `已重灌 ${result.done} 篇，${result.failed} 篇失败（原因看状态列）；用时 ${seconds}s`
      )
    } else {
      ElMessage.success(`${result.done} 篇已全部重灌完成，用时 ${seconds}s`)
    }
    await loadList()
  } finally {
    reembedding.value = false
  }
}

const hasRows = computed(() => rows.value.length > 0)

/** 切片里存的是原文（带 markdown 标记），展示时剥掉，和问答页保持一致 */
function plain(text: string): string {
  return text
    .replace(/^>\s?/gm, '')
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/\*\*(.+?)\*\*/g, '$1')
    .replace(/`([^`]+)`/g, '$1')
}

onMounted(loadList)
</script>

<template>
  <div class="kb-page">
    <el-card shadow="never">
      <div class="toolbar">
        <div class="title">知识库文档</div>
        <el-button :loading="reembedding" :disabled="reembedding" @click="reembedAll">
          全部重灌向量
        </el-button>
        <el-button type="primary" :disabled="reembedding" @click="uploadVisible = true">
          上传文档
        </el-button>
      </div>

      <el-table v-loading="loading" :data="rows" empty-text="还没有文档，先上传一份">
        <el-table-column prop="title" label="标题" min-width="180" />
        <el-table-column prop="category_label" label="分类" width="90" />
        <el-table-column label="版本" width="80">
          <template #default="{ row }">v{{ row.version }}</template>
        </el-table-column>
        <el-table-column prop="chunk_count" label="切片" width="80" />
        <el-table-column label="状态" width="160">
          <template #default="{ row }">
            <el-tag :type="statusType(row.vector_status)" size="small">
              {{ KB_VECTOR_STATUS_LABEL[row.vector_status] ?? row.vector_status }}
            </el-tag>
            <div v-if="row.vector_error" class="vec-error">{{ row.vector_error }}</div>
          </template>
        </el-table-column>
        <el-table-column prop="source_name" label="文件" min-width="160" />
        <el-table-column label="操作" width="180" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openDetail(row)">切片</el-button>
            <el-button link type="primary" @click="reindex(row)">重灌向量</el-button>
          </template>
        </el-table-column>
      </el-table>

      <el-pagination
        v-if="hasRows"
        v-model:current-page="page"
        v-model:page-size="pageSize"
        class="pager"
        layout="total, prev, pager, next"
        :total="total"
        @current-change="loadList"
      />
    </el-card>

    <el-dialog v-model="uploadVisible" title="上传文档" width="480px">
      <el-form label-width="80px">
        <el-form-item label="文件">
          <el-upload
            :auto-upload="false"
            :limit="1"
            accept=".md,.markdown,.txt,.docx,.pdf"
            :on-change="onFileChange"
          >
            <el-button>选择文件</el-button>
            <template #tip>
              <div class="tip">支持 md / txt / docx / pdf，PDF 只取文本层</div>
            </template>
          </el-upload>
        </el-form-item>
        <el-form-item label="标题">
          <el-input v-model="form.title" placeholder="不填则用文件名" />
        </el-form-item>
        <el-form-item label="分类">
          <el-select v-model="form.category" style="width: 100%">
            <el-option
              v-for="item in KB_CATEGORY_OPTIONS"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="可见范围">
          <el-select v-model="form.perm_scope" style="width: 100%">
            <el-option label="全员可见" value="all" />
            <el-option label="本部门可见" value="dept" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="uploadVisible = false">取消</el-button>
        <el-button type="primary" :loading="uploading" @click="submitUpload">上传</el-button>
      </template>
    </el-dialog>

    <el-drawer v-model="detailVisible" title="切片明细" size="560px">
      <div v-loading="detailLoading">
        <div v-if="detail" class="detail-head">
          <div class="detail-title">{{ detail.title }}</div>
          <div class="tip">
            {{ detail.chunk_count }} 块 · {{ detail.category_label }} · {{ detail.source_name }}
          </div>
        </div>
        <div v-if="versions.length > 1" class="versions">
          <div class="versions-title">历史版本（只有当前版本参与问答）</div>
          <div v-for="item in versions" :key="item.id" class="version-row">
            <span class="version-no">v{{ item.version }}</span>
            <span class="tip">{{ item.chunk_count }} 块</span>
            <el-tag v-if="item.is_current" size="small" type="success">当前</el-tag>
            <el-button v-else link type="primary" @click="restoreVersion(item)">
              回滚到此版本
            </el-button>
          </div>
        </div>
        <div v-for="chunk in detail?.chunks ?? []" :key="chunk.id" class="chunk">
          <div class="chunk-path">
            #{{ chunk.ordinal }} {{ chunk.section_path || '（无章节）' }}
            <el-tag v-if="chunk.embedded" size="small" type="success">已向量化</el-tag>
            <el-tag v-else size="small" type="info">无向量</el-tag>
          </div>
          <div class="chunk-text">{{ plain(chunk.text) }}</div>
        </div>
      </div>
    </el-drawer>
  </div>
</template>

<style scoped>
.kb-page {
  padding: 12px;
}
.toolbar {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-bottom: 12px;
}
.title {
  margin-right: auto;
  font-size: 16px;
  font-weight: 600;
}
.vec-error {
  margin-top: 2px;
  font-size: 11px;
  line-height: 1.4;
  color: #909399;
}
.pager {
  margin-top: 12px;
  justify-content: flex-end;
}
.tip {
  color: #909399;
  font-size: 12px;
}
.detail-head {
  margin-bottom: 12px;
}
.versions {
  margin-bottom: 12px;
  padding: 8px 10px;
  background: #f5f7fa;
  border-radius: 4px;
}
.versions-title {
  font-size: 12px;
  color: #909399;
  margin-bottom: 6px;
}
.version-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 2px 0;
}
.version-no {
  font-weight: 600;
}
.detail-title {
  font-size: 15px;
  font-weight: 600;
}
.chunk {
  padding: 10px 0;
  border-bottom: 1px dashed #ebeef5;
}
.chunk-path {
  color: #606266;
  font-size: 12px;
  margin-bottom: 4px;
}
.chunk-text {
  white-space: pre-wrap;
  line-height: 1.6;
}
</style>
