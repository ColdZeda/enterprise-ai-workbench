<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  ElButton,
  ElDialog,
  ElDrawer,
  ElEmpty,
  ElInput,
  ElInputNumber,
  ElMessage,
  ElPagination,
  ElTable,
  ElTableColumn,
  ElTag
} from 'element-plus'
import dayjs from 'dayjs'
import {
  listPayablesApi,
  listPaymentsApi,
  payPayableApi,
  PAYABLE_STATUS_LABEL,
  type PayableInfo,
  type PaymentInfo
} from '@/api/finance'
import { listSuppliersApi, type SupplierInfo } from '@/api/masterdata'

const loading = ref(false)
const rows = ref<PayableInfo[]>([])
const page = ref(1)
const pageSize = ref(10)
const total = ref(0)
const statusFilter = ref('')
const supplierMap = ref<Record<number, SupplierInfo>>({})

const payVisible = ref(false)
const paying = ref(false)
const current = ref<PayableInfo>()
const payAmount = ref<number>(0)
const payRemark = ref('')

const recordVisible = ref(false)
const records = ref<PaymentInfo[]>([])
const recordLoading = ref(false)

const STATUS_TYPE: Record<string, string> = {
  unpaid: 'warning',
  partially_paid: 'warning',
  paid: 'success',
  void: 'info'
}

const isOverdue = (row: PayableInfo) =>
  row.status !== 'paid' && row.status !== 'void' && row.due_date < dayjs().format('YYYY-MM-DD')

const outstanding = (row: PayableInfo) => Number(row.amount ?? 0) - Number(row.paid_amount ?? 0)

const summary = computed(() => {
  const unpaid = rows.value.filter((row) => row.status !== 'paid' && row.status !== 'void')
  const totalOutstanding = unpaid.reduce((sum, row) => sum + outstanding(row), 0)
  const overdue = unpaid.filter(isOverdue)
  return {
    count: unpaid.length,
    outstanding: totalOutstanding,
    overdueCount: overdue.length,
    overdueAmount: overdue.reduce((sum, row) => sum + outstanding(row), 0)
  }
})

const money = (value: unknown) => Number(value ?? 0).toFixed(2)
const supplierName = (id: number) => supplierMap.value[id]?.name ?? `#${id}`
const canPay = (row: PayableInfo) =>
  row.status !== 'paid' && row.status !== 'void' && outstanding(row) > 0.0001

const load = async () => {
  loading.value = true
  try {
    const res = await listPayablesApi({
      status: statusFilter.value || undefined,
      page: page.value,
      page_size: pageSize.value
    })
    rows.value = res.data?.items ?? []
    total.value = res.data?.total ?? 0
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  const res = await listSuppliersApi({ page: 1, page_size: 100 }).catch(() => undefined)
  const map: Record<number, SupplierInfo> = {}
  for (const supplier of res?.data?.items ?? []) map[supplier.id] = supplier
  supplierMap.value = map
  await load()
})

const switchStatus = async (value: string) => {
  statusFilter.value = value
  page.value = 1
  await load()
}

const openPay = (row: PayableInfo) => {
  current.value = row
  payAmount.value = Number(outstanding(row).toFixed(2))
  payRemark.value = ''
  payVisible.value = true
}

const newIdempotencyKey = (): string => {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) return crypto.randomUUID()
  return `pay-${Date.now()}-${Math.random().toString(16).slice(2)}`
}

const submitPay = async () => {
  if (!current.value) return
  if (!payAmount.value || payAmount.value <= 0) {
    ElMessage.warning('付款金额必须大于 0')
    return
  }

  paying.value = true
  try {
    const res = await payPayableApi(current.value.id, {
      amount: payAmount.value,
      idempotency_key: newIdempotencyKey(),
      remark: payRemark.value.trim() || undefined
    })
    const data = res.data
    if (data.replayed) {
      ElMessage.info('这笔已经入账过（幂等键命中），没有重复扣款')
    } else {
      ElMessage.success(
        `已付 ${money(data.payment.amount)}，未付余额 ${money(data.outstanding)}（${
          PAYABLE_STATUS_LABEL[data.payable_status] ?? data.payable_status
        }）`
      )
    }
    payVisible.value = false
    await load()
  } finally {
    paying.value = false
  }
}

const openRecords = async (row: PayableInfo) => {
  current.value = row
  recordVisible.value = true
  recordLoading.value = true
  try {
    const res = await listPaymentsApi(row.id)
    records.value = res.data ?? []
  } finally {
    recordLoading.value = false
  }
}
</script>

<template>
  <div class="pay">
    <div class="pay__bar">
      <div class="pay__tabs">
        <ElButton
          v-for="item in [
            { key: '', label: '全部' },
            { key: 'unpaid', label: '未付' },
            { key: 'partially_paid', label: '部分付款' },
            { key: 'paid', label: '已付清' },
            { key: 'void', label: '已作废' }
          ]"
          :key="item.key"
          size="small"
          :type="statusFilter === item.key ? 'primary' : 'default'"
          @click="switchStatus(item.key)"
        >
          {{ item.label }}
        </ElButton>
      </div>
      <span class="pay__tip">
        应付由收货自动产生，到期日 = 收货日 + 供应商账期。付款可多次，付满自动结清；
        每次提交都带幂等键，连点只入账一次。
      </span>
    </div>

    <div class="pay__stats">
      <div class="pay__stat">
        <span class="pay__num">{{ summary.count }}</span>
        <span class="pay__label">未结清笔数（本页）</span>
      </div>
      <div class="pay__stat">
        <span class="pay__num">{{ money(summary.outstanding) }}</span>
        <span class="pay__label">未结清金额（本页）</span>
      </div>
      <div class="pay__stat pay__stat--danger">
        <span class="pay__num">{{ summary.overdueCount }}</span>
        <span class="pay__label">逾期笔数（本页）</span>
      </div>
      <div class="pay__stat pay__stat--danger">
        <span class="pay__num">{{ money(summary.overdueAmount) }}</span>
        <span class="pay__label">逾期金额（本页）</span>
      </div>
    </div>

    <ElTable v-loading="loading" :data="rows" size="default" border>
      <ElTableColumn prop="id" label="#" width="70" />
      <ElTableColumn label="供应商" min-width="150">
        <template #default="{ row }">{{ supplierName(row.supplier_id) }}</template>
      </ElTableColumn>
      <ElTableColumn label="来源收货单" width="110">
        <template #default="{ row }">#{{ row.source_receipt_id }}</template>
      </ElTableColumn>
      <ElTableColumn label="应付金额" width="110" align="right">
        <template #default="{ row }">{{ money(row.amount) }}</template>
      </ElTableColumn>
      <ElTableColumn label="已付" width="100" align="right">
        <template #default="{ row }">{{ money(row.paid_amount) }}</template>
      </ElTableColumn>
      <ElTableColumn label="未付" width="100" align="right">
        <template #default="{ row }">
          <b>{{ money(outstanding(row)) }}</b>
        </template>
      </ElTableColumn>
      <ElTableColumn label="到期日" width="150">
        <template #default="{ row }">
          <span :class="{ pay__overdue: isOverdue(row) }">{{ row.due_date }}</span>
          <ElTag v-if="isOverdue(row)" type="danger" size="small" class="pay__tag">逾期</ElTag>
        </template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="100">
        <template #default="{ row }">
          <ElTag :type="STATUS_TYPE[row.status] as never" size="small">
            {{ PAYABLE_STATUS_LABEL[row.status] ?? row.status }}
          </ElTag>
        </template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="130" fixed="right">
        <template #default="{ row }">
          <ElButton v-if="canPay(row)" link type="primary" size="small" @click="openPay(row)">
            付款
          </ElButton>
          <ElButton link size="small" @click="openRecords(row)">记录</ElButton>
        </template>
      </ElTableColumn>
      <template #empty>
        <ElEmpty description="没有应付——收货之后才会产生" :image-size="80" />
      </template>
    </ElTable>

    <div class="pay__pager">
      <ElPagination
        v-model:current-page="page"
        :page-size="pageSize"
        :total="total"
        layout="total, prev, pager, next"
        @current-change="load"
      />
    </div>

    <ElDialog v-model="payVisible" title="付款" width="480px">
      <div v-if="current" class="pay__form">
        <div class="pay__row">
          <span class="pay__row-label">应付</span>
          <span>#{{ current.id }} · {{ supplierName(current.supplier_id) }}</span>
        </div>
        <div class="pay__row">
          <span class="pay__row-label">账面</span>
          <span>
            应付 {{ money(current.amount) }} · 已付 {{ money(current.paid_amount) }} ·
            <b>未付 {{ money(outstanding(current)) }}</b>
          </span>
        </div>
        <div class="pay__row">
          <span class="pay__row-label">本次付款</span>
          <ElInputNumber
            v-model="payAmount"
            :min="0.01"
            :max="outstanding(current)"
            :precision="2"
            :step="1"
            controls-position="right"
          />
        </div>
        <div class="pay__row">
          <span class="pay__row-label">备注</span>
          <ElInput v-model="payRemark" placeholder="可选，比如：银行转账尾号 3382" />
        </div>
        <p class="pay__hint">
          金额超出未付余额会被服务端拒绝；幂等键本次现场生成，重复点击不会重复入账。
        </p>
      </div>
      <template #footer>
        <ElButton @click="payVisible = false">取消</ElButton>
        <ElButton type="primary" :loading="paying" @click="submitPay">确认付款</ElButton>
      </template>
    </ElDialog>

    <ElDrawer v-model="recordVisible" title="付款记录" size="560px">
      <div v-loading="recordLoading">
        <ElEmpty
          v-if="records.length === 0"
          description="这笔应付还没有付款记录"
          :image-size="70"
        />
        <ElTable v-else :data="records" size="small" border>
          <ElTableColumn prop="id" label="#" width="60" />
          <ElTableColumn label="金额" width="110" align="right">
            <template #default="{ row }">{{ money(row.amount) }}</template>
          </ElTableColumn>
          <ElTableColumn label="付款时间" width="160">
            <template #default="{ row }">{{
              dayjs(row.paid_at).format('YYYY-MM-DD HH:mm')
            }}</template>
          </ElTableColumn>
          <ElTableColumn label="状态" width="90">
            <template #default="{ row }">
              <ElTag size="small" :type="row.status === 'posted' ? 'success' : 'info'">
                {{ row.status === 'posted' ? '已入账' : row.status }}
              </ElTag>
            </template>
          </ElTableColumn>
          <ElTableColumn prop="remark" label="备注" show-overflow-tooltip />
        </ElTable>
      </div>
    </ElDrawer>
  </div>
</template>

<style lang="less" scoped>
.pay {
  padding: 16px;

  &__bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 12px;
  }

  &__tabs {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }

  &__tip {
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }

  &__stats {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
    gap: 12px;
    margin-bottom: 14px;
  }

  &__stat {
    display: flex;
    flex-direction: column;
    padding: 14px 16px;
    background: var(--el-bg-color);
    border-left: 3px solid var(--el-color-primary);
    border-radius: 8px;

    &--danger {
      border-left-color: var(--el-color-danger);
    }
  }

  &__num {
    font-size: 22px;
    font-weight: 600;
  }

  &__label {
    margin-top: 4px;
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }

  &__overdue {
    color: var(--el-color-danger);
    font-weight: 600;
  }

  &__tag {
    margin-left: 6px;
  }

  &__pager {
    display: flex;
    justify-content: flex-end;
    margin-top: 12px;
  }

  &__form {
    display: flex;
    flex-direction: column;
    gap: 14px;
  }

  &__row {
    display: flex;
    align-items: center;
    gap: 12px;
    font-size: 13px;
  }

  &__row-label {
    width: 76px;
    flex: 0 0 76px;
    color: var(--el-text-color-secondary);
  }

  &__hint {
    margin: 0;
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }
}
</style>
