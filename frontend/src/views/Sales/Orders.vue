<script setup lang="ts">
import { onMounted, ref } from 'vue'
import {
  ElButton,
  ElCard,
  ElDialog,
  ElDrawer,
  ElForm,
  ElFormItem,
  ElInput,
  ElInputNumber,
  ElMessage,
  ElMessageBox,
  ElOption,
  ElPagination,
  ElSelect,
  ElTable,
  ElTableColumn,
  ElTag
} from 'element-plus'

import { listCrmCustomersApi } from '@/api/crm'
import { listItemsApi } from '@/api/masterdata'
import type { CrmCustomerInfo } from '@/api/crm'
import type { ItemInfo } from '@/api/masterdata'
import {
  ORDER_STATUS_OPTIONS,
  businessReportApi,
  cancelSalesOrderApi,
  confirmSalesOrderApi,
  createSalesOrderApi,
  listSalesOrdersApi,
  salesOrderDetailApi
} from '@/api/sales'
import type { BusinessReport, SalesOrderDetail, SalesOrderInfo } from '@/api/sales'

const loading = ref(false)
const rows = ref<SalesOrderInfo[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const status = ref('')
const keyword = ref('')
const report = ref<BusinessReport | null>(null)

const customers = ref<CrmCustomerInfo[]>([])
const items = ref<ItemInfo[]>([])

const createVisible = ref(false)
const saving = ref(false)
const form = ref({
  customer_id: undefined as number | undefined,
  delivery_date: '',
  remark: '',
  lines: [{ item_id: undefined as number | undefined, qty: 1, unit_price: 0 }]
})

const detailVisible = ref(false)
const detail = ref<SalesOrderDetail | null>(null)

function statusType(value: string): 'success' | 'warning' | 'info' | 'primary' {
  if (value === 'shipped') return 'success'
  if (value === 'confirmed') return 'warning'
  if (value === 'cancelled') return 'info'
  return 'primary'
}

function money(value: number | string | null | undefined) {
  if (value === null || value === undefined) return '0.00'
  return Number(value).toFixed(2)
}

async function loadList() {
  loading.value = true
  try {
    const res = await listSalesOrdersApi({
      status: status.value || undefined,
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

async function loadReport() {
  try {
    const res = await businessReportApi()
    report.value = res.data ?? null
  } catch {
    report.value = null
  }
}

async function loadOptions() {
  const [customerRes, itemRes] = await Promise.all([
    listCrmCustomersApi({ page_size: 100 }),
    listItemsApi({ page_size: 100 })
  ])
  customers.value = customerRes.data?.items ?? []
  items.value = itemRes.data?.items ?? []
}

function addLine() {
  form.value.lines.push({ item_id: undefined, qty: 1, unit_price: 0 })
}

function removeLine(index: number) {
  form.value.lines.splice(index, 1)
  if (!form.value.lines.length) addLine()
}

function onItemChange(line: { item_id?: number; unit_price: number }) {
  const picked = items.value.find((item) => item.id === line.item_id)
  if (picked && !line.unit_price) {
    // 默认按采购价 × 2 预填，销售可以改（演示口径，不是业务规则）
    line.unit_price = Number((Number(picked.purchase_price) * 2).toFixed(2))
  }
}

const previewTotal = () =>
  form.value.lines.reduce((sum, line) => sum + (line.qty || 0) * (line.unit_price || 0), 0)

function openCreate() {
  form.value = {
    customer_id: undefined,
    delivery_date: '',
    remark: '',
    lines: [{ item_id: undefined, qty: 1, unit_price: 0 }]
  }
  createVisible.value = true
  if (!customers.value.length) loadOptions()
}

async function submitCreate() {
  if (!form.value.customer_id) {
    ElMessage.warning('请选择客户')
    return
  }
  const lines = form.value.lines.filter((line) => line.item_id && line.qty > 0)
  if (!lines.length) {
    ElMessage.warning('至少一行明细')
    return
  }
  saving.value = true
  try {
    await createSalesOrderApi({
      customer_id: form.value.customer_id,
      items: lines.map((line) => ({
        item_id: line.item_id,
        qty: line.qty,
        unit_price: line.unit_price
      })),
      delivery_date: form.value.delivery_date || null,
      remark: form.value.remark || null
    })
    ElMessage.success('订单已建（草稿）')
    createVisible.value = false
    await Promise.all([loadList(), loadReport()])
  } finally {
    saving.value = false
  }
}

async function openDetail(row: SalesOrderInfo) {
  detailVisible.value = true
  detail.value = null
  const res = await salesOrderDetailApi(row.id)
  detail.value = res.data ?? null
}

async function confirm(row: SalesOrderInfo) {
  await ElMessageBox.confirm(`确认订单 ${row.no}？确认后才可出库。`, '确认订单', {
    type: 'warning'
  })
  await confirmSalesOrderApi(row.id)
  ElMessage.success('已确认')
  await Promise.all([loadList(), loadReport()])
}

async function cancel(row: SalesOrderInfo) {
  await ElMessageBox.confirm(`取消订单 ${row.no}？`, '取消订单', { type: 'warning' })
  await cancelSalesOrderApi(row.id)
  ElMessage.success('已取消')
  await Promise.all([loadList(), loadReport()])
}

onMounted(async () => {
  await Promise.all([loadList(), loadReport()])
})
</script>

<template>
  <div class="sales">
    <el-card shadow="never" class="report">
      <div class="report-row">
        <span
          >今日订单 <b>{{ report?.orders ?? 0 }}</b></span
        >
        <span
          >下单金额 <b>{{ money(report?.order_amount) }}</b></span
        >
        <span
          >今日出库 <b>{{ report?.shipped ?? 0 }}</b></span
        >
        <span
          >出库金额 <b>{{ money(report?.shipped_amount) }}</b></span
        >
        <span
          >待出库 <b>{{ report?.pending_ship ?? 0 }}</b></span
        >
        <span
          >低库存 <b>{{ report?.low_stock ?? 0 }}</b></span
        >
      </div>
    </el-card>

    <el-card shadow="never">
      <div class="head">
        <div class="filters">
          <el-input
            v-model="keyword"
            placeholder="单号 / 客户"
            clearable
            style="width: 200px"
            @keydown.enter="loadList"
          />
          <el-select v-model="status" placeholder="状态" clearable style="width: 130px">
            <el-option
              v-for="item in ORDER_STATUS_OPTIONS"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
          <el-button @click="loadList">查询</el-button>
        </div>
        <el-button type="primary" @click="openCreate">新建订单</el-button>
      </div>

      <el-table v-loading="loading" :data="rows" border size="small">
        <el-table-column prop="no" label="单号" width="170" />
        <el-table-column prop="customer_name" label="客户" width="110" />
        <el-table-column label="金额" width="110">
          <template #default="{ row }">{{ money(row.total_amount) }}</template>
        </el-table-column>
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)" size="small">{{ row.status_label }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="delivery_date" label="交期" width="110" />
        <el-table-column prop="remark" label="备注" min-width="160" />
        <el-table-column label="操作" width="200" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openDetail(row)">详情</el-button>
            <el-button v-if="row.status === 'draft'" link type="primary" @click="confirm(row)">
              确认
            </el-button>
            <el-button
              v-if="row.status === 'draft' || row.status === 'confirmed'"
              link
              type="warning"
              @click="cancel(row)"
            >
              取消
            </el-button>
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

    <el-dialog v-model="createVisible" title="新建销售订单" width="760px">
      <el-form label-width="80px">
        <el-form-item label="客户" required>
          <el-select v-model="form.customer_id" filterable style="width: 320px">
            <el-option
              v-for="item in customers"
              :key="item.id"
              :label="`${item.customer_name}（${item.company_name || '—'}）`"
              :value="item.id"
            />
          </el-select>
          <span class="tip">只能给自己名下的客户开单</span>
        </el-form-item>
        <el-form-item label="交期">
          <el-input v-model="form.delivery_date" placeholder="2026-12-10" style="width: 320px" />
        </el-form-item>

        <el-form-item label="明细">
          <div class="lines">
            <div v-for="(line, index) in form.lines" :key="index" class="line">
              <el-select
                v-model="line.item_id"
                filterable
                placeholder="物料"
                style="width: 240px"
                @change="onItemChange(line)"
              >
                <el-option
                  v-for="item in items"
                  :key="item.id"
                  :label="`${item.code} ${item.name}`"
                  :value="item.id"
                />
              </el-select>
              <el-input-number v-model="line.qty" :min="0.001" :step="1" style="width: 130px" />
              <el-input-number
                v-model="line.unit_price"
                :min="0"
                :precision="2"
                :step="0.1"
                style="width: 130px"
              />
              <el-button link type="danger" @click="removeLine(index)">删除</el-button>
            </div>
            <el-button link type="primary" @click="addLine">+ 加一行</el-button>
            <div class="preview">合计（预览）：{{ money(previewTotal()) }} · 服务端会重算</div>
          </div>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="form.remark" type="textarea" :rows="2" maxlength="500" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="createVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submitCreate">保存草稿</el-button>
      </template>
    </el-dialog>

    <el-drawer v-model="detailVisible" title="订单详情" size="620px">
      <template v-if="detail">
        <div class="detail-head">
          <b>{{ detail.no }}</b>
          <el-tag :type="statusType(detail.status)" size="small">{{ detail.status_label }}</el-tag>
        </div>
        <div class="detail-row">客户：{{ detail.customer_name }}</div>
        <div class="detail-row">金额：{{ money(detail.total_amount) }}</div>
        <div class="detail-row">交期：{{ detail.delivery_date || '—' }}</div>
        <div class="detail-row">出库时间：{{ detail.shipped_at || '—' }}</div>
        <div class="detail-row">备注：{{ detail.remark || '—' }}</div>

        <el-table :data="detail.items" border size="small" class="detail-table">
          <el-table-column prop="item_name" label="物料" min-width="140" />
          <el-table-column label="数量" width="100">
            <template #default="{ row }">{{ Number(row.qty) }}</template>
          </el-table-column>
          <el-table-column label="单价" width="100">
            <template #default="{ row }">{{ money(row.unit_price) }}</template>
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
.sales {
  padding: 12px;
}
.report {
  margin-bottom: 12px;
}
.report-row span {
  margin-right: 20px;
  color: #606266;
}
.head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.filters {
  display: flex;
  gap: 8px;
}
.pager {
  margin-top: 12px;
  justify-content: flex-end;
}
.lines {
  width: 100%;
}
.line {
  display: flex;
  gap: 8px;
  margin-bottom: 8px;
}
.preview {
  color: #909399;
  font-size: 12px;
  margin-top: 4px;
}
.tip {
  color: #909399;
  font-size: 12px;
  margin-left: 8px;
}
.detail-head {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 16px;
  margin-bottom: 8px;
}
.detail-row {
  color: #606266;
  line-height: 1.9;
}
.detail-table {
  margin-top: 12px;
}
</style>
