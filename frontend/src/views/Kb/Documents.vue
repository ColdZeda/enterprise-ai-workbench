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
  reindexKbDocumentApi,
  uploadKbDocumentApi
} from '@/api/kb'
import type { KbDocumentDetail, KbDocumentInfo } from '@/api/kb'

const loading = ref(false)
const rows = ref<KbDocumentInfo[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)

const detailVisible = ref(false)
const detail = ref<KbDocumentDetail | null>(null)
const detailLoading = ref(false)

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
    const data = res.data
    if (data?.vector_status === 2) {
      ElMessage.warning(`文档已入库，但向量化失败：${data.vector_error ?? '未知原因'}`)
    } else {
      ElMessage.success(`已入库，切出 ${data?.chunk_count ?? 0} 块`)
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
  try {
    const res = await kbDocumentDetailApi(row.id)
    detail.value = res.data ?? null
  } finally {
    detailLoading.value = false
  }
}

async function reindex(row: KbDocumentInfo) {
  const res = await reindexKbDocumentApi(row.id)
  const payload = res.data as { reindexed?: boolean } | null
  if (payload?.reindexed) ElMessage.success('已重新向量化')
  else ElMessage.warning('未能向量化，请检查向量模型是否可用')
  await loadList()
}

const hasRows = computed(() => rows.value.length > 0)

onMounted(loadList)
</script>

<template>
  <div class="kb-page">
    <el-card shadow="never">
      <div class="toolbar">
        <div class="title">知识库文档</div>
        <el-button type="primary" @click="uploadVisible = true">上传文档</el-button>
      </div>

      <el-table v-loading="loading" :data="rows" empty-text="还没有文档，先上传一份">
        <el-table-column prop="title" label="标题" min-width="180" />
        <el-table-column prop="category_label" label="分类" width="90" />
        <el-table-column prop="chunk_count" label="切片" width="80" />
        <el-table-column label="状态" width="120">
          <template #default="{ row }">
            <el-tag :type="statusType(row.vector_status)" size="small">
              {{ KB_VECTOR_STATUS_LABEL[row.vector_status] ?? row.vector_status }}
            </el-tag>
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
        <div v-for="chunk in detail?.chunks ?? []" :key="chunk.id" class="chunk">
          <div class="chunk-path">
            #{{ chunk.ordinal }} {{ chunk.section_path || '（无章节）' }}
            <el-tag v-if="chunk.embedded" size="small" type="success">已向量化</el-tag>
            <el-tag v-else size="small" type="info">无向量</el-tag>
          </div>
          <div class="chunk-text">{{ chunk.text }}</div>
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
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}
.title {
  font-size: 16px;
  font-weight: 600;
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
