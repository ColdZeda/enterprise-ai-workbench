<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  ElButton,
  ElEmpty,
  ElMessage,
  ElMessageBox,
  ElPagination,
  ElTable,
  ElTableColumn,
  ElTag
} from 'element-plus'
import dayjs from 'dayjs'
import {
  getRequestApi,
  listReceiptsApi,
  listRequestsApi,
  receiveRequestApi,
  reverseReceiptApi,
  type PurchaseRequest,
  type Receipt
} from '@/api/purchase'
import { listItemsApi, listSuppliersApi, type ItemInfo, type SupplierInfo } from '@/api/masterdata'

const tab = ref<'pending' | 'receipts'>('pending')

const loading = ref(false)
const pending = ref<PurchaseRequest[]>([])
const receipts = ref<Receipt[]>([])
const page = ref(1)
const pageSize = ref(10)
const total = ref(0)

const itemMap = ref<Record<number, ItemInfo>>({})
const supplierMap = ref<Record<number, SupplierInfo>>({})

const RECEIPT_LABEL: Record<string, string> = {
  none: '未收货',
  partial: '部分收货',
  full: '已收货'
}

const RECEIPT_STATUS_LABEL: Record<string, string> = {
  posted: '已入账',
  reversed: '已撤销'
}

const loadLookups = async () => {
  if (Object.keys(itemMap.value).length === 0) {
    const res = await listItemsApi({ page: 1, page_size: 100 })
    const map: Record<number, ItemInfo> = {}
    for (const item of res.data?.items ?? []) map[item.id] = item
    itemMap.value = map
  }
  if (Object.keys(supplierMap.value).length === 0) {
    const res = await listSuppliersApi({ page: 1, page_size: 100 })
    const map: Record<number, SupplierInfo> = {}
    for (const supplier of res.data?.items ?? []) map[supplier.id] = supplier
    supplierMap.value = map
  }
}

/** 待收货 = 审批已通过且还没整单收完。接口只支持按审批状态筛，收货状态在客户端过滤 */
const loadPending = async () => {
  loading.value = true
  try {
    const res = await listRequestsApi({ approval_status: 'approved', page: 1, page_size: 100 })
    pending.value = (res.data?.items ?? []).filter((row) => row.receipt_status !== 'full')
  } finally {
    loading.value = false
  }
}

const loadReceipts = async () => {
  loading.value = true
  try {
    const res = await listReceiptsApi({ page: page.value, page_size: pageSize.value })
    receipts.value = res.data?.items ?? []
    total.value = res.data?.total ?? 0
  } finally {
    loading.value = false
  }
}

const load = async () => {
  await loadLookups()
  if (tab.value === 'pending') await loadPending()
  else await loadReceipts()
}

onMounted(load)

const switchTab = async (name: 'pending' | 'receipts') => {
  tab.value = name
  page.value = 1
  await load()
}

const supplierName = (id: number) => supplierMap.value[id]?.name ?? `#${id}`
const money = (value: unknown) => Number(value ?? 0).toFixed(2)
const itemLabel = (itemId: number) => {
  const item = itemMap.value[itemId]
  return item ? `${item.code} ${item.name}` : `#${itemId}`
}

const doReceive = async (row: PurchaseRequest) => {
  const detail = await getRequestApi(row.id).then((res) => res.data)
  const html = (detail.items ?? [])
    .map((line) => `${itemLabel(line.item_id)} × ${Number(line.qty).toFixed(3)}`)
    .join('<br/>')

  const ok = await ElMessageBox.confirm(
    `<div style="line-height:1.8">整单收货会一次性把全部明细入库，并生成应付。<br/>${html}</div>`,
    `确认收货 ${detail.no}？`,
    {
      dangerouslyUseHTMLString: true,
      type: 'warning',
      confirmButtonText: '确认收货',
      cancelButtonText: '取消'
    }
  )
    .then(() => true)
    .catch(() => false)
  if (!ok) return

  try {
    const res = await receiveRequestApi(row.id)
    ElMessage.success(`已生成收货单 ${res.data.receipt_no}`)
    await load()
  } catch {
    // 409 = 已经收过了 / 状态不对，拦截器已提示；刷新让页面回到真实状态
    await load()
  }
}

const doReverse = async (row: Receipt) => {
  const ok = await ElMessageBox.confirm(
    '撤销收货会回滚库存并作废对应应付。只有「未付款 + 未产生后续」才允许，不满足会被拒绝。',
    `撤销收货单 ${row.receipt_no}？`,
    { type: 'warning', confirmButtonText: '撤销', cancelButtonText: '取消' }
  )
    .then(() => true)
    .catch(() => false)
  if (!ok) return

  try {
    await reverseReceiptApi(row.id)
    ElMessage.success('已撤销')
    await load()
  } catch {
    await load()
  }
}

const pendingTotal = computed(() => pending.value.length)
</script>

<template>
  <div class="rc">
    <div class="rc__bar">
      <div class="rc__tabs">
        <ElButton
          size="small"
          :type="tab === 'pending' ? 'primary' : 'default'"
          @click="switchTab('pending')"
        >
          待收货（{{ pendingTotal }}）
        </ElButton>
        <ElButton
          size="small"
          :type="tab === 'receipts' ? 'primary' : 'default'"
          @click="switchTab('receipts')"
        >
          收货单
        </ElButton>
      </div>
      <span class="rc__tip">
        收货是整单动作：一次收完所有明细，重复点会被服务端拦（409）。撤销要满足未付款且未产生后续。
      </span>
    </div>

    <ElTable v-if="tab === 'pending'" v-loading="loading" :data="pending" size="default" border>
      <ElTableColumn prop="no" label="单号" width="180">
        <template #default="{ row }"
          ><code>{{ row.no }}</code></template
        >
      </ElTableColumn>
      <ElTableColumn label="供应商" min-width="160">
        <template #default="{ row }">{{ supplierName(row.supplier_id) }}</template>
      </ElTableColumn>
      <ElTableColumn label="金额" width="120" align="right">
        <template #default="{ row }">{{ money(row.total_amount) }}</template>
      </ElTableColumn>
      <ElTableColumn label="收货状态" width="110">
        <template #default="{ row }">
          <ElTag size="small" type="info">{{
            RECEIPT_LABEL[row.receipt_status] ?? row.receipt_status
          }}</ElTag>
        </template>
      </ElTableColumn>
      <ElTableColumn label="来源" width="100">
        <template #default="{ row }">
          <ElTag v-if="row.source_draft_id" size="small" type="warning" effect="plain"
            >AI 草稿</ElTag
          >
          <span v-else class="rc__muted">人工</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="审批时间" width="150">
        <template #default="{ row }">
          {{ row.approved_at ? dayjs(row.approved_at).format('MM-DD HH:mm') : '—' }}
        </template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="110" fixed="right">
        <template #default="{ row }">
          <ElButton link type="primary" size="small" @click="doReceive(row)">整单收货</ElButton>
        </template>
      </ElTableColumn>
      <template #empty>
        <ElEmpty description="没有待收货的单——审批通过的单才会出现在这里" :image-size="80" />
      </template>
    </ElTable>

    <template v-else>
      <ElTable v-loading="loading" :data="receipts" size="default" border>
        <ElTableColumn prop="receipt_no" label="收货单号" width="190">
          <template #default="{ row }"
            ><code>{{ row.receipt_no }}</code></template
          >
        </ElTableColumn>
        <ElTableColumn label="来源申请" width="110">
          <template #default="{ row }">#{{ row.request_id }}</template>
        </ElTableColumn>
        <ElTableColumn label="状态" width="100">
          <template #default="{ row }">
            <ElTag size="small" :type="row.status === 'reversed' ? 'info' : 'success'">
              {{ RECEIPT_STATUS_LABEL[row.status] ?? row.status }}
            </ElTag>
          </template>
        </ElTableColumn>
        <ElTableColumn label="收货时间" width="160">
          <template #default="{ row }">{{
            dayjs(row.received_at).format('YYYY-MM-DD HH:mm')
          }}</template>
        </ElTableColumn>
        <ElTableColumn label="撤销时间" width="160">
          <template #default="{ row }">
            {{ row.reversed_at ? dayjs(row.reversed_at).format('YYYY-MM-DD HH:mm') : '—' }}
          </template>
        </ElTableColumn>
        <ElTableColumn label="操作" width="110" fixed="right">
          <template #default="{ row }">
            <ElButton
              v-if="row.status === 'posted'"
              link
              type="danger"
              size="small"
              @click="doReverse(row)"
            >
              撤销收货
            </ElButton>
            <span v-else class="rc__muted">—</span>
          </template>
        </ElTableColumn>
        <template #empty>
          <ElEmpty description="还没有收货单" :image-size="80" />
        </template>
      </ElTable>

      <div class="rc__pager">
        <ElPagination
          v-model:current-page="page"
          :page-size="pageSize"
          :total="total"
          layout="total, prev, pager, next"
          @current-change="loadReceipts"
        />
      </div>
    </template>
  </div>
</template>

<style lang="less" scoped>
.rc {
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
    gap: 8px;
  }

  &__tip {
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }

  &__muted {
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }

  &__pager {
    display: flex;
    justify-content: flex-end;
    margin-top: 12px;
  }
}
</style>
