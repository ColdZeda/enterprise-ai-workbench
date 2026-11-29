<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElButton, ElEmpty, ElPagination, ElTable, ElTableColumn, ElTag } from 'element-plus'
import dayjs from 'dayjs'
import { listPayablesApi, PAYABLE_STATUS_LABEL, type PayableInfo } from '@/api/finance'
import { listSuppliersApi, type SupplierInfo } from '@/api/masterdata'

const loading = ref(false)
const rows = ref<PayableInfo[]>([])
const page = ref(1)
const pageSize = ref(10)
const total = ref(0)
const statusFilter = ref('')
const supplierMap = ref<Record<number, SupplierInfo>>({})

const STATUS_TYPE: Record<string, string> = {
  unpaid: 'warning',
  partial: 'warning',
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
</script>

<template>
  <div class="pay">
    <div class="pay__bar">
      <div class="pay__tabs">
        <ElButton
          v-for="item in [
            { key: '', label: '全部' },
            { key: 'unpaid', label: '未付' },
            { key: 'partial', label: '部分付款' },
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
        应付由收货自动产生，到期日 = 收货日 + 供应商账期。付款动作要写入
        `fin_payment`（幂等），本期还没做。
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
      <ElTableColumn label="供应商" min-width="160">
        <template #default="{ row }">{{ supplierName(row.supplier_id) }}</template>
      </ElTableColumn>
      <ElTableColumn label="来源收货单" width="120">
        <template #default="{ row }">#{{ row.source_receipt_id }}</template>
      </ElTableColumn>
      <ElTableColumn label="应付金额" width="120" align="right">
        <template #default="{ row }">{{ money(row.amount) }}</template>
      </ElTableColumn>
      <ElTableColumn label="已付" width="110" align="right">
        <template #default="{ row }">{{ money(row.paid_amount) }}</template>
      </ElTableColumn>
      <ElTableColumn label="未付" width="110" align="right">
        <template #default="{ row }">{{ money(outstanding(row)) }}</template>
      </ElTableColumn>
      <ElTableColumn label="到期日" width="130">
        <template #default="{ row }">
          <span :class="{ pay__overdue: isOverdue(row) }">{{ row.due_date }}</span>
          <ElTag v-if="isOverdue(row)" type="danger" size="small" class="pay__tag">逾期</ElTag>
        </template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="110">
        <template #default="{ row }">
          <ElTag :type="STATUS_TYPE[row.status] as never" size="small">
            {{ PAYABLE_STATUS_LABEL[row.status] ?? row.status }}
          </ElTag>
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
}
</style>
