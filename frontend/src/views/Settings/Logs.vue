<script setup lang="ts">
import { onMounted, ref } from 'vue'
import {
  ElButton,
  ElDescriptions,
  ElDescriptionsItem,
  ElDrawer,
  ElInput,
  ElOption,
  ElPagination,
  ElSelect,
  ElTable,
  ElTableColumn,
  ElTag
} from 'element-plus'

import dayjs from 'dayjs'
import { listOperLogsApi, type OperLogInfo } from '@/api/settings'

const loading = ref(false)
const rows = ref<OperLogInfo[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const module = ref('')
const action = ref('')
const detail = ref<OperLogInfo | null>(null)
const drawerOpen = ref(false)

/** 后端中间件按路径第二段给模块名，这里列出常见值，省得每次手打 */
const MODULES = ['auth', 'org', 'md', 'purchase', 'inv', 'fin', 'kb', 'crm', 'so', 'prod', 'partner', 'risk', 'agent', 'settings']

async function load() {
  loading.value = true
  try {
    const res = await listOperLogsApi({
      module: module.value || undefined,
      action: action.value || undefined,
      page: page.value,
      page_size: pageSize.value
    })
    rows.value = res.data.items || []
    total.value = res.data.total || 0
  } finally {
    loading.value = false
  }
}

function search() {
  page.value = 1
  load()
}

function openDetail(row: OperLogInfo) {
  detail.value = row
  drawerOpen.value = true
}

onMounted(load)
</script>

<template>
  <el-card shadow="never">
    <div class="head">
      <span class="title">操作日志</span>
      <span class="hint">只记写操作（POST/PUT/PATCH/DELETE）：GET 在访问日志里，重复记只是让表变大</span>
      <div class="spacer"></div>
      <el-select v-model="module" placeholder="模块" size="small" clearable style="width: 130px" @change="search">
        <el-option v-for="item in MODULES" :key="item" :label="item" :value="item" />
      </el-select>
      <el-input v-model="action" placeholder="动作，如 update_config" size="small" clearable style="width: 180px" @keyup.enter="search" />
      <el-button size="small" type="primary" @click="search">查询</el-button>
    </div>

    <el-table v-loading="loading" :data="rows" border size="small" @row-click="openDetail">
      <el-table-column label="时间" width="150">
        <template #default="{ row }">{{ dayjs(row.created_at).format('MM-DD HH:mm:ss') }}</template>
      </el-table-column>
      <el-table-column prop="username" label="操作人" width="100" />
      <el-table-column prop="module" label="模块" width="100" />
      <el-table-column prop="action" label="动作" width="140" />
      <el-table-column label="请求" min-width="240">
        <template #default="{ row }">
          <el-tag size="small" type="info">{{ row.method }}</el-tag>
          <span class="path">{{ row.path }}</span>
        </template>
      </el-table-column>
      <el-table-column label="状态" width="80">
        <template #default="{ row }">
          <el-tag size="small" :type="row.status_code < 400 ? 'success' : 'danger'">
            {{ row.status_code }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="耗时" width="80">
        <template #default="{ row }">{{ row.duration_ms }} ms</template>
      </el-table-column>
      <el-table-column prop="detail" label="说明" min-width="260" show-overflow-tooltip />
    </el-table>

    <div class="foot">
      <el-pagination
        v-model:current-page="page"
        v-model:page-size="pageSize"
        :total="total"
        :page-sizes="[20, 50, 100]"
        layout="total, sizes, prev, pager, next"
        size="small"
        @current-change="load"
        @size-change="search"
      />
    </div>

    <el-drawer v-model="drawerOpen" title="操作详情" size="520px">
      <el-descriptions v-if="detail" :column="1" border size="small">
        <el-descriptions-item label="时间">
          {{ dayjs(detail.created_at).format('YYYY-MM-DD HH:mm:ss') }}
        </el-descriptions-item>
        <el-descriptions-item label="操作人">
          {{ detail.username || '未认证' }}（id={{ detail.user_id }}）
        </el-descriptions-item>
        <el-descriptions-item label="模块 / 动作">{{ detail.module }} / {{ detail.action }}</el-descriptions-item>
        <el-descriptions-item label="请求">{{ detail.method }} {{ detail.path }}</el-descriptions-item>
        <el-descriptions-item label="状态 / 耗时">
          {{ detail.status_code }} ／ {{ detail.duration_ms }} ms
        </el-descriptions-item>
        <el-descriptions-item label="来源 IP">{{ detail.ip || '—' }}</el-descriptions-item>
        <el-descriptions-item label="trace_id">{{ detail.trace_id || '—' }}</el-descriptions-item>
        <el-descriptions-item label="说明">{{ detail.detail || '—' }}</el-descriptions-item>
      </el-descriptions>
    </el-drawer>
  </el-card>
</template>

<style scoped>
.head {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-bottom: 10px;
}
.title {
  font-size: 16px;
  font-weight: 600;
}
.hint {
  font-size: 12px;
  color: #909399;
}
.spacer {
  flex: 1;
}
.path {
  margin-left: 6px;
  font-size: 12px;
  color: #606266;
}
.foot {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
}
</style>
