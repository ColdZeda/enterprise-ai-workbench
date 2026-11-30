<script setup lang="ts">
import { onMounted, ref } from 'vue'
import {
  ElAlert,
  ElButton,
  ElMessage,
  ElOption,
  ElPagination,
  ElSelect,
  ElTable,
  ElTableColumn,
  ElTag
} from 'element-plus'

import dayjs from 'dayjs'
import { listStockWarnsApi, scanStockWarnsApi, type StockWarnInfo } from '@/api/inventory'

const loading = ref(false)
const scanning = ref(false)
const rows = ref<StockWarnInfo[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const status = ref('open')

async function load() {
  loading.value = true
  try {
    const res = await listStockWarnsApi({
      status: status.value || undefined,
      page: page.value,
      page_size: pageSize.value
    })
    rows.value = res.data.items || []
    total.value = res.data.total || 0
  } finally {
    loading.value = false
  }
}

async function scan() {
  scanning.value = true
  try {
    const res = await scanStockWarnsApi()
    ElMessage.success(
      `扫完：新增 ${res.data.created}、更新 ${res.data.updated}、自动收口 ${res.data.closed}`
    )
    await load()
  } finally {
    scanning.value = false
  }
}

function search() {
  page.value = 1
  load()
}

onMounted(load)
</script>

<template>
  <el-card shadow="never">
    <div class="head">
      <span class="title">库存预警台账</span>
      <span class="hint">阈值 = 安全库存 × 系数（设置页可改）；扫描是幂等的，恢复后自动收口</span>
      <div class="spacer"></div>
      <el-select v-model="status" size="small" style="width: 130px" @change="search">
        <el-option label="进行中" value="open" />
        <el-option label="已恢复" value="closed" />
        <el-option label="全部" value="" />
      </el-select>
      <el-button size="small" :loading="loading" @click="load">刷新</el-button>
      <el-button type="primary" size="small" :loading="scanning" @click="scan">扫一次</el-button>
    </div>

    <el-alert
      type="info"
      :closable="false"
      show-icon
      class="tip"
      title="这张表只记「扫出来的结果」，规则只有一条：物料自己的安全库存 × 系数。物料改名或恢复后，历史行不删。"
    />

    <el-table v-loading="loading" :data="rows" border size="small">
      <el-table-column label="物料" min-width="200">
        <template #default="{ row }">
          <div>{{ row.item_name }}</div>
          <div class="code">{{ row.item_code }}</div>
        </template>
      </el-table-column>
      <el-table-column label="库存 / 阈值" width="150">
        <template #default="{ row }">
          <b>{{ row.stock_num }}</b> / {{ row.threshold }}
        </template>
      </el-table-column>
      <el-table-column label="缺口" width="90">
        <template #default="{ row }">{{ row.gap_qty }}</template>
      </el-table-column>
      <el-table-column label="等级" width="90">
        <template #default="{ row }">
          <el-tag size="small" :type="row.level === 'critical' ? 'danger' : 'warning'">
            {{ row.level_label }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="状态" width="90">
        <template #default="{ row }">
          <el-tag size="small" :type="row.status === 'open' ? 'danger' : 'info'">
            {{ row.status_label }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="首次发现" width="150">
        <template #default="{ row }">{{ dayjs(row.first_seen_at).format('MM-DD HH:mm:ss') }}</template>
      </el-table-column>
      <el-table-column label="最近一次" width="150">
        <template #default="{ row }">{{ dayjs(row.last_seen_at).format('MM-DD HH:mm:ss') }}</template>
      </el-table-column>
      <el-table-column label="恢复时间" width="150">
        <template #default="{ row }">
          {{ row.closed_at ? dayjs(row.closed_at).format('MM-DD HH:mm:ss') : '—' }}
        </template>
      </el-table-column>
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
.tip {
  margin-bottom: 10px;
}
.code {
  font-size: 12px;
  color: #909399;
}
.foot {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
}
</style>
