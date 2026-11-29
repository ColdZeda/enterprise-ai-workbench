<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  ElButton,
  ElDrawer,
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
  approveRequestApi,
  cancelRequestApi,
  deleteRequestApi,
  getRequestApi,
  listRequestsApi,
  rejectRequestApi,
  reopenRequestApi,
  submitRequestApi,
  type PurchaseRequest
} from '@/api/purchase'
import { listItemsApi, listSuppliersApi, type ItemInfo, type SupplierInfo } from '@/api/masterdata'
import { useUserStore } from '@/store/modules/user'
import CreateDialog from './CreateDialog.vue'
import RequestDetail from './RequestDetail.vue'

const props = defineProps<{ mode: 'mine' | 'approve' }>()

const isApproveMode = computed(() => props.mode === 'approve')

const userStore = useUserStore()

const STATUS_LABEL: Record<string, string> = {
  draft: '草稿',
  pending: '待审批',
  approved: '已通过',
  rejected: '已驳回',
  cancelled: '已取消'
}

const STATUS_TYPE: Record<string, string> = {
  draft: 'info',
  pending: 'warning',
  approved: 'success',
  rejected: 'danger',
  cancelled: 'info'
}

const RECEIPT_LABEL: Record<string, string> = {
  none: '未收货',
  partial: '部分收货',
  full: '已收货'
}

const loading = ref(false)
const rows = ref<PurchaseRequest[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const statusFilter = ref<string>(isApproveMode.value ? 'pending' : '')

const itemMap = ref<Record<number, ItemInfo>>({})
const supplierMap = ref<Record<number, SupplierInfo>>({})

const createVisible = ref(false)
const drawerVisible = ref(false)
const detail = ref<PurchaseRequest>()
const detailLoading = ref(false)
const comment = ref('')

const canApprove = computed(() => userStore.hasMenu('purchase:approve'))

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

const load = async () => {
  loading.value = true
  try {
    const res = await listRequestsApi({
      approval_status: statusFilter.value || undefined,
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
  await Promise.allSettled([loadLookups(), load()])
})

const switchStatus = async (value: string) => {
  statusFilter.value = value
  page.value = 1
  await load()
}

const openDetail = async (row: PurchaseRequest) => {
  drawerVisible.value = true
  comment.value = ''
  detailLoading.value = true
  try {
    const res = await getRequestApi(row.id)
    detail.value = res.data
  } finally {
    detailLoading.value = false
  }
}

const refreshDetail = async () => {
  if (!detail.value) return
  const id = detail.value.id
  const res = await getRequestApi(id)
  detail.value = res.data
  await load()
}

const confirmBox = async (message: string, title: string) =>
  ElMessageBox.confirm(message, title, {
    type: 'warning',
    confirmButtonText: '确定',
    cancelButtonText: '取消'
  })
    .then(() => true)
    .catch(() => false)

const act = async (name: 'submit' | 'cancel' | 'delete' | 'reopen' | 'approve' | 'reject') => {
  const current = detail.value
  if (!current) return

  const comments: Record<typeof name, [string, string]> = {
    submit: ['提交后进入审批流程，期间不能删除。', '提交审批？'],
    delete: ['删除后不可恢复（只有草稿能删）。', '删除草稿？'],
    cancel: ['取消后这张单不再流转。', '取消申请？'],
    reopen: ['退回草稿后可以改内容再重新提交。', '退回草稿？'],
    approve: ['通过后进入可收货状态，库存与应付随之产生。', '审批通过？'],
    reject: ['驳回后申请人可以退回草稿修改。', '驳回申请？']
  }

  const [message, title] = comments[name]
  if (!(await confirmBox(message, title))) return

  try {
    switch (name) {
      case 'submit':
        await submitRequestApi(current.id, current.version)
        break
      case 'delete':
        await deleteRequestApi(current.id)
        break
      case 'cancel':
        await cancelRequestApi(current.id, current.version, comment.value || undefined)
        break
      case 'reopen':
        await reopenRequestApi(current.id, current.version)
        break
      case 'approve':
        await approveRequestApi(current.id, current.version, comment.value || undefined)
        break
      case 'reject':
        await rejectRequestApi(current.id, current.version, comment.value || undefined)
        break
    }
    ElMessage.success('已处理')
    if (name === 'delete') {
      drawerVisible.value = false
      detail.value = undefined
      await load()
      return
    }
    await refreshDetail()
  } catch {
    // 409（版本冲突）/403（越权）由拦截器提示，这里只负责刷新到最新状态
    await refreshDetail().catch(() => {})
  }
}

const onCreate = async (id: number) => {
  await load()
  await openDetail({ id } as PurchaseRequest)
}

const money = (value: unknown) => Number(value ?? 0).toFixed(2)
const supplierName = (id: number) => supplierMap.value[id]?.name ?? `#${id}`
const isOwner = (row: PurchaseRequest) =>
  userStore.isSuper || row.applicant_id === userStore.getUserInfo?.id
</script>

<template>
  <div class="req">
    <div class="req__bar">
      <div class="req__tabs">
        <ElButton
          v-for="item in [
            { key: '', label: '全部' },
            { key: 'draft', label: '草稿' },
            { key: 'pending', label: '待审批' },
            { key: 'approved', label: '已通过' },
            { key: 'rejected', label: '已驳回' },
            { key: 'cancelled', label: '已取消' }
          ]"
          :key="item.key"
          size="small"
          :type="statusFilter === item.key ? 'primary' : 'default'"
          @click="switchStatus(item.key)"
        >
          {{ item.label }}
        </ElButton>
      </div>
      <div class="req__right">
        <span class="req__tip">
          {{
            isApproveMode
              ? '这里只列待审批的单；通过后由仓管收货、财务付款'
              : '草稿只有本人能改；提交后进入审批，审批通过才能收货'
          }}
        </span>
        <ElButton v-if="!isApproveMode" type="primary" size="small" @click="createVisible = true">
          新建申请
        </ElButton>
      </div>
    </div>

    <ElTable v-loading="loading" :data="rows" size="default" border>
      <ElTableColumn prop="no" label="单号" width="180">
        <template #default="{ row }">
          <code>{{ row.no }}</code>
        </template>
      </ElTableColumn>
      <ElTableColumn label="供应商" min-width="150">
        <template #default="{ row }">{{ supplierName(row.supplier_id) }}</template>
      </ElTableColumn>
      <ElTableColumn label="理由" min-width="160" show-overflow-tooltip>
        <template #default="{ row }">{{ row.reason || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="金额" width="120" align="right">
        <template #default="{ row }">{{ money(row.total_amount) }}</template>
      </ElTableColumn>
      <ElTableColumn label="审批" width="100">
        <template #default="{ row }">
          <ElTag :type="STATUS_TYPE[row.approval_status] as never" size="small">
            {{ STATUS_LABEL[row.approval_status] ?? row.approval_status }}
          </ElTag>
        </template>
      </ElTableColumn>
      <ElTableColumn label="收货" width="100">
        <template #default="{ row }">
          {{ RECEIPT_LABEL[row.receipt_status] ?? row.receipt_status }}
        </template>
      </ElTableColumn>
      <ElTableColumn label="来源" width="90">
        <template #default="{ row }">
          <ElTag v-if="row.source_draft_id" size="small" type="warning" effect="plain"
            >AI 草稿</ElTag
          >
          <span v-else class="req__muted">人工</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="创建时间" width="150">
        <template #default="{ row }">{{ dayjs(row.created_at).format('MM-DD HH:mm') }}</template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="90" fixed="right">
        <template #default="{ row }">
          <ElButton link type="primary" size="small" @click="openDetail(row)">查看</ElButton>
        </template>
      </ElTableColumn>
      <template #empty>
        <ElEmpty
          :description="isApproveMode ? '没有待审批的单' : '还没有采购申请'"
          :image-size="80"
        />
      </template>
    </ElTable>

    <div class="req__pager">
      <ElPagination
        v-model:current-page="page"
        :page-size="pageSize"
        :total="total"
        layout="total, prev, pager, next"
        @current-change="load"
      />
    </div>

    <CreateDialog v-model="createVisible" @created="onCreate" />

    <ElDrawer v-model="drawerVisible" title="采购申请详情" size="720px">
      <div v-loading="detailLoading">
        <RequestDetail
          :request="detail"
          :item-map="itemMap"
          :supplier-map="supplierMap"
          :can-approve="canApprove"
          :is-owner="detail ? isOwner(detail) : false"
          :comment="comment"
          @update:comment="(value: string) => (comment = value)"
          @act="act"
        />
      </div>
    </ElDrawer>
  </div>
</template>

<style lang="less" scoped>
.req {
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

  &__right {
    display: flex;
    align-items: center;
    gap: 12px;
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

  &__comment {
    margin-top: 16px;
  }
}
</style>
