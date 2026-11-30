<script setup lang="ts">
import { onMounted, ref } from 'vue'
import {
  ElButton,
  ElCard,
  ElDrawer,
  ElMessage,
  ElMessageBox,
  ElPagination,
  ElTable,
  ElTableColumn,
  ElTag
} from 'element-plus'

import { listPendingShipApi, salesOrderDetailApi, shipSalesOrderApi } from '@/api/sales'
import type { SalesOrderDetail, SalesOrderInfo } from '@/api/sales'

const loading = ref(false)
const rows = ref<SalesOrderInfo[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)

const detailVisible = ref(false)
const detail = ref<SalesOrderDetail | null>(null)

function money(value: number | string | null | undefined) {
  if (value === null || value === undefined) return '0.00'
  return Number(value).toFixed(2)
}

async function loadList() {
  loading.value = true
  try {
    const res = await listPendingShipApi({ page: page.value, page_size: pageSize.value })
    rows.value = res.data?.items ?? []
    total.value = res.data?.total ?? 0
  } finally {
    loading.value = false
  }
}

async function openDetail(row: SalesOrderInfo) {
  detailVisible.value = true
  detail.value = null
  const res = await salesOrderDetailApi(row.id)
  detail.value = res.data ?? null
}

async function ship(row: SalesOrderInfo) {
  await ElMessageBox.confirm(`整单出库 ${row.no}？库存会立刻扣减，出库后不能取消。`, '整单出库', {
    type: 'warning'
  })
  try {
    const res = await shipSalesOrderApi(row.id)
    ElMessage.success(`出库完成，写入 ${res.data?.movements ?? 0} 条库存流水`)
  } catch (error) {
    // 库存不足这类错误要让人看到原因，别吞掉
    ElMessage.error((error as Error).message || '出库失败')
  }
  await loadList()
}

onMounted(loadList)
</script>

<template>
  <div class="shipping">
    <el-card shadow="never">
      <div class="head">
        <span class="title">待出库</span>
        <span class="hint">这里是全公司的已确认订单（仓库视角），出库后库存实时扣减</span>
      </div>

      <el-table v-loading="loading" :data="rows" border size="small">
        <el-table-column prop="no" label="单号" width="180" />
        <el-table-column prop="customer_name" label="客户" width="120" />
        <el-table-column label="金额" width="110">
          <template #default="{ row }">{{ money(row.total_amount) }}</template>
        </el-table-column>
        <el-table-column prop="delivery_date" label="交期" width="110" />
        <el-table-column label="状态" width="100">
          <template #default>
            <el-tag size="small" type="warning">已确认</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="remark" label="备注" min-width="160" />
        <el-table-column label="操作" width="170" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openDetail(row)">明细</el-button>
            <el-button link type="success" @click="ship(row)">出库</el-button>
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

    <el-drawer v-model="detailVisible" title="订单明细" size="560px">
      <template v-if="detail">
        <div class="detail-head">
          <b>{{ detail.no }}</b>
          <span class="customer">{{ detail.customer_name }}</span>
        </div>
        <el-table :data="detail.items" border size="small">
          <el-table-column prop="item_name" label="物料" min-width="140" />
          <el-table-column label="数量" width="100">
            <template #default="{ row }">{{ Number(row.qty) }}</template>
          </el-table-column>
          <el-table-column label="金额" width="110">
            <template #default="{ row }">{{ money(row.amount) }}</template>
          </el-table-column>
        </el-table>
      </template>
    </el-drawer>
  </div>
</template>

<style scoped>
.shipping {
  padding: 12px;
}
.head {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 12px;
}
.title {
  font-size: 16px;
  font-weight: 600;
}
.hint {
  color: #909399;
  font-size: 12px;
}
.pager {
  margin-top: 12px;
  justify-content: flex-end;
}
.detail-head {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 10px;
}
.customer {
  color: #606266;
}
</style>
