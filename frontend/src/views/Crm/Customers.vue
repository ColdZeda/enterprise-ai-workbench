<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  ElButton,
  ElCard,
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
  ElTag
} from 'element-plus'

import {
  GRADE_OPTIONS,
  FOLLOW_TYPE_OPTIONS,
  createCrmCustomerApi,
  createCrmFollowApi,
  crmCustomerDetailApi,
  crmStatApi,
  listCrmCustomersApi,
  releaseCrmCustomerApi,
  updateCrmCustomerApi
} from '@/api/crm'
import type { CrmCustomerDetail, CrmCustomerInfo, CrmStat } from '@/api/crm'
import { DataIO } from '@/components/DataIO'
import { useUserStore } from '@/store/modules/user'

const userStore = useUserStore()
/** 页面准入是 `crm:customer` 或 `crm:public`（公海也能进），导入导出只认前者 */
const canImport = computed(() => userStore.hasMenu('crm:customer'))
/** 导出跟着页面上的筛选走：现在看到什么就导出什么 */
const exportParams = () => ({
  keyword: keyword.value || undefined,
  grade: grade.value || undefined
})
const importHint =
  '必填：客户名称；等级填 A/B/C/D，留空默认 C。列请用下载的模板，改名、加列都会被拒。'

const loading = ref(false)
const rows = ref<CrmCustomerInfo[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const keyword = ref('')
const grade = ref('')
const stat = ref<CrmStat | null>(null)

const formVisible = ref(false)
const saving = ref(false)
const editingId = ref<number | null>(null)
const form = ref({
  customer_name: '',
  company_name: '',
  phone: '',
  tags: '',
  grade: 'C',
  remark: ''
})

const detailVisible = ref(false)
const detail = ref<CrmCustomerDetail | null>(null)
const detailLoading = ref(false)
const followForm = ref({ follow_type: 'phone', content: '', next_follow_time: '' })

function gradeType(value: string) {
  if (value === 'A') return 'danger'
  if (value === 'B') return 'warning'
  if (value === 'C') return 'info'
  return 'info'
}

function fmt(value: string | null) {
  if (!value) return '—'
  return new Date(value).toLocaleString('zh-CN', { hour12: false })
}

async function loadList() {
  loading.value = true
  try {
    const res = await listCrmCustomersApi({
      keyword: keyword.value || undefined,
      grade: grade.value || undefined,
      page: page.value,
      page_size: pageSize.value
    })
    rows.value = res.data?.items ?? []
    total.value = res.data?.total ?? 0
  } finally {
    loading.value = false
  }
}

async function loadStat() {
  const res = await crmStatApi()
  stat.value = res.data ?? null
}

/** 导入完成后列表和顶上那三个数字都要重算，只刷列表会留下"手头客户 2"这种旧数 */
async function onImported() {
  await Promise.allSettled([loadList(), loadStat()])
}

function openCreate() {
  editingId.value = null
  form.value = { customer_name: '', company_name: '', phone: '', tags: '', grade: 'C', remark: '' }
  formVisible.value = true
}

function openEdit(row: CrmCustomerInfo) {
  editingId.value = row.id
  form.value = {
    customer_name: row.customer_name,
    company_name: row.company_name ?? '',
    phone: row.phone ?? '',
    tags: row.tags ?? '',
    grade: row.grade,
    remark: row.remark ?? ''
  }
  formVisible.value = true
}

async function submitForm() {
  if (!form.value.customer_name.trim()) {
    ElMessage.warning('客户姓名必填')
    return
  }
  saving.value = true
  try {
    if (editingId.value === null) {
      await createCrmCustomerApi({ ...form.value })
      ElMessage.success('客户已建档')
    } else {
      await updateCrmCustomerApi(editingId.value, { ...form.value })
      ElMessage.success('已保存')
    }
    formVisible.value = false
    await Promise.all([loadList(), loadStat()])
  } finally {
    saving.value = false
  }
}

async function openDetail(row: CrmCustomerInfo) {
  detailVisible.value = true
  detailLoading.value = true
  detail.value = null
  followForm.value = { follow_type: 'phone', content: '', next_follow_time: '' }
  try {
    const res = await crmCustomerDetailApi(row.id)
    detail.value = res.data ?? null
  } finally {
    detailLoading.value = false
  }
}

async function submitFollow() {
  const target = detail.value
  if (!target) return
  if (!followForm.value.content.trim()) {
    ElMessage.warning('跟进内容必填')
    return
  }
  const payload: Record<string, unknown> = {
    follow_type: followForm.value.follow_type,
    content: followForm.value.content
  }
  if (followForm.value.next_follow_time) {
    payload.next_follow_time = new Date(followForm.value.next_follow_time).toISOString()
  }
  await createCrmFollowApi(target.id, payload)
  ElMessage.success('跟进已记录')
  await openDetail(target)
  await loadList()
}

async function release(row: CrmCustomerInfo) {
  await ElMessageBox.confirm(`把「${row.customer_name}」放回公海？`, '释放客户', {
    type: 'warning'
  })
  await releaseCrmCustomerApi(row.id)
  ElMessage.success('已释放到公海')
  await Promise.all([loadList(), loadStat()])
}

onMounted(async () => {
  await Promise.all([loadList(), loadStat()])
})
</script>

<template>
  <div class="crm">
    <el-card shadow="never">
      <div class="head">
        <div class="stats">
          <span
            >手头客户 <b>{{ stat?.mine ?? 0 }}</b></span
          >
          <span
            >A 高意向 <b>{{ stat?.by_grade?.A ?? 0 }}</b></span
          >
          <span
            >公海 <b>{{ stat?.public ?? 0 }}</b></span
          >
        </div>
        <div class="head-actions">
          <DataIO
            v-if="canImport"
            kind="customer"
            :export-params="exportParams"
            :hint="importHint"
            @imported="onImported"
          />
          <el-button type="primary" @click="openCreate">新建客户</el-button>
        </div>
      </div>

      <div class="filters">
        <el-input
          v-model="keyword"
          placeholder="客户名 / 公司 / 电话"
          clearable
          style="width: 240px"
          @keydown.enter="loadList"
        />
        <el-select v-model="grade" placeholder="等级" clearable style="width: 140px">
          <el-option
            v-for="item in GRADE_OPTIONS"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </el-select>
        <el-button @click="loadList">查询</el-button>
      </div>

      <el-table v-loading="loading" :data="rows" border size="small">
        <el-table-column prop="customer_name" label="客户" width="110" />
        <el-table-column prop="company_name" label="公司" min-width="180" />
        <el-table-column prop="phone" label="电话" width="130" />
        <el-table-column label="等级" width="90">
          <template #default="{ row }">
            <el-tag :type="gradeType(row.grade)" size="small">{{ row.grade_label }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="最近跟进" width="170">
          <template #default="{ row }">{{ fmt(row.last_follow_time) }}</template>
        </el-table-column>
        <el-table-column label="下次跟进" width="170">
          <template #default="{ row }">{{ fmt(row.next_follow_time) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="200" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openDetail(row)">详情 / 跟进</el-button>
            <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
            <el-button link type="warning" @click="release(row)">释放</el-button>
          </template>
        </el-table-column>
      </el-table>

      <el-pagination
        class="pager"
        layout="total, prev, pager, next"
        :total="total"
        :page-size="pageSize"
        :current-page="page"
        @current-change="
          (value: number) => {
            page = value
            loadList()
          }
        "
      />
    </el-card>

    <el-dialog v-model="formVisible" :title="editingId ? '编辑客户' : '新建客户'" width="520px">
      <el-form label-width="90px">
        <el-form-item label="客户姓名" required>
          <el-input v-model="form.customer_name" maxlength="128" />
        </el-form-item>
        <el-form-item label="公司">
          <el-input v-model="form.company_name" maxlength="255" />
        </el-form-item>
        <el-form-item label="电话">
          <el-input v-model="form.phone" maxlength="32" />
        </el-form-item>
        <el-form-item label="等级">
          <el-select v-model="form.grade" style="width: 100%">
            <el-option
              v-for="item in GRADE_OPTIONS"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="标签">
          <el-input v-model="form.tags" maxlength="512" placeholder="逗号分隔" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="form.remark" type="textarea" :rows="3" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="formVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submitForm">保存</el-button>
      </template>
    </el-dialog>

    <el-drawer v-model="detailVisible" title="客户详情" size="620px">
      <div v-if="detailLoading">加载中…</div>
      <template v-else-if="detail">
        <el-card shadow="never" class="detail-card">
          <div class="detail-name">
            {{ detail.customer_name }}
            <el-tag :type="gradeType(detail.grade)" size="small">{{ detail.grade_label }}</el-tag>
          </div>
          <div class="detail-row">公司：{{ detail.company_name || '—' }}</div>
          <div class="detail-row">电话：{{ detail.phone || '—' }}</div>
          <div class="detail-row">标签：{{ detail.tags || '—' }}</div>
          <div class="detail-row">最近跟进：{{ fmt(detail.last_follow_time) }}</div>
          <div class="detail-row">备注：{{ detail.remark || '—' }}</div>
        </el-card>

        <el-card shadow="never" class="detail-card">
          <div class="section-title">新增跟进</div>
          <el-form label-width="90px">
            <el-form-item label="方式">
              <el-select v-model="followForm.follow_type" style="width: 100%">
                <el-option
                  v-for="item in FOLLOW_TYPE_OPTIONS"
                  :key="item.value"
                  :label="item.label"
                  :value="item.value"
                />
              </el-select>
            </el-form-item>
            <el-form-item label="内容" required>
              <el-input v-model="followForm.content" type="textarea" :rows="3" maxlength="2000" />
            </el-form-item>
            <el-form-item label="下次跟进">
              <el-input v-model="followForm.next_follow_time" placeholder="2026-12-05 10:00" />
            </el-form-item>
          </el-form>
          <el-button type="primary" @click="submitFollow">记录跟进</el-button>
        </el-card>

        <el-card shadow="never" class="detail-card">
          <div class="section-title">跟进记录（{{ detail.follows.length }}）</div>
          <div v-for="item in detail.follows" :key="item.id" class="follow">
            <div class="follow-head">
              <el-tag size="small">{{ item.follow_type_label }}</el-tag>
              <span class="follow-time">{{ fmt(item.created_at) }}</span>
            </div>
            <div class="follow-content">{{ item.content }}</div>
          </div>
          <div v-if="!detail.follows.length" class="empty">还没有跟进记录</div>
        </el-card>
      </template>
    </el-drawer>
  </div>
</template>

<style scoped>
.crm {
  padding: 12px;
}
.head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.head-actions {
  display: flex;
  gap: 8px;
  align-items: center;
}
.stats span {
  margin-right: 18px;
  color: #606266;
}
.filters {
  display: flex;
  gap: 8px;
  margin: 12px 0;
}
.pager {
  margin-top: 12px;
  justify-content: flex-end;
}
.detail-card {
  margin-bottom: 12px;
}
.detail-name {
  font-size: 16px;
  font-weight: 600;
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}
.detail-row {
  color: #606266;
  line-height: 1.9;
}
.section-title {
  font-weight: 600;
  margin-bottom: 8px;
}
.follow {
  padding: 8px 0;
  border-bottom: 1px dashed #ebeef5;
}
.follow-head {
  display: flex;
  align-items: center;
  gap: 8px;
}
.follow-time {
  color: #909399;
  font-size: 12px;
}
.follow-content {
  margin-top: 4px;
  white-space: pre-wrap;
}
.empty {
  color: #909399;
}
</style>
