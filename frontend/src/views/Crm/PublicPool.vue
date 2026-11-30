<script setup lang="ts">
import { onMounted, ref } from 'vue'
import {
  ElButton,
  ElCard,
  ElInput,
  ElMessage,
  ElMessageBox,
  ElPagination,
  ElTable,
  ElTableColumn,
  ElTag
} from 'element-plus'

import { claimCrmCustomersApi, listCrmCustomersApi, triggerCrmRecycleApi } from '@/api/crm'
import type { CrmCustomerInfo } from '@/api/crm'

const loading = ref(false)
const rows = ref<CrmCustomerInfo[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const keyword = ref('')
const selected = ref<CrmCustomerInfo[]>([])
const recycling = ref(false)

function fmt(value: string | null) {
  if (!value) return '—'
  return new Date(value).toLocaleString('zh-CN', { hour12: false })
}

async function loadList() {
  loading.value = true
  try {
    const res = await listCrmCustomersApi({
      is_public: true,
      keyword: keyword.value || undefined,
      page: page.value,
      page_size: pageSize.value
    })
    rows.value = res.data?.items ?? []
    total.value = res.data?.total ?? 0
  } finally {
    loading.value = false
  }
}

function onSelectionChange(list: CrmCustomerInfo[]) {
  selected.value = list
}

async function claim(ids: number[]) {
  if (!ids.length) {
    ElMessage.warning('先选要认领的客户')
    return
  }
  const res = await claimCrmCustomersApi(ids)
  const claimed = res.data?.claimed ?? 0
  const skipped = res.data?.skipped ?? 0
  if (claimed && !skipped) {
    ElMessage.success(`认领成功 ${claimed} 个`)
  } else if (claimed && skipped) {
    ElMessage.warning(`认领 ${claimed} 个，${skipped} 个已被别人抢走`)
  } else {
    ElMessage.warning('一个都没抢到，可能刚被别人认领了')
  }
  page.value = 1
  await loadList()
}

async function runRecycle() {
  await ElMessageBox.confirm(
    '把闲置太久的私海客户放回公海？后台每小时也会自动跑一次。',
    '执行回收',
    { type: 'warning' }
  )
  recycling.value = true
  try {
    const res = await triggerCrmRecycleApi()
    const recycled = res.data?.recycled ?? 0
    if (recycled < 0) {
      ElMessage.info('另一个进程正在回收，这次跳过')
    } else {
      ElMessage.success(`回收了 ${recycled} 个客户（闲置超过 ${res.data?.days ?? 0} 天）`)
    }
    page.value = 1
    await loadList()
  } finally {
    recycling.value = false
  }
}

onMounted(loadList)
</script>

<template>
  <div class="pool">
    <el-card shadow="never">
      <div class="head">
        <div>
          <span class="title">客户公海</span>
          <span class="hint">私海客户闲置超期会自动回到这里，谁先认领归谁</span>
        </div>
        <div>
          <el-button :loading="recycling" @click="runRecycle">跑一次回收</el-button>
          <el-button
            type="primary"
            :disabled="!selected.length"
            @click="claim(selected.map((i) => i.id))"
          >
            认领选中（{{ selected.length }}）
          </el-button>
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
        <el-button @click="loadList">查询</el-button>
      </div>

      <el-table
        v-loading="loading"
        :data="rows"
        border
        size="small"
        @selection-change="onSelectionChange"
      >
        <el-table-column type="selection" width="44" />
        <el-table-column prop="customer_name" label="客户" width="110" />
        <el-table-column prop="company_name" label="公司" min-width="180" />
        <el-table-column prop="phone" label="电话" width="130" />
        <el-table-column label="等级" width="90">
          <template #default="{ row }">
            <el-tag size="small">{{ row.grade_label }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="进公海前最近跟进" width="180">
          <template #default="{ row }">{{ fmt(row.last_follow_time) }}</template>
        </el-table-column>
        <el-table-column prop="remark" label="备注" min-width="160" />
        <el-table-column label="操作" width="100" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="claim([row.id])">认领</el-button>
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
  </div>
</template>

<style scoped>
.pool {
  padding: 12px;
}
.head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.title {
  font-size: 16px;
  font-weight: 600;
  margin-right: 8px;
}
.hint {
  color: #909399;
  font-size: 12px;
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
</style>
