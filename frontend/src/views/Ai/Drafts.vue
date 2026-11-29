<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  ElAlert,
  ElButton,
  ElDescriptions,
  ElDescriptionsItem,
  ElDrawer,
  ElEmpty,
  ElInput,
  ElMessage,
  ElMessageBox,
  ElPagination,
  ElTable,
  ElTableColumn,
  ElTag
} from 'element-plus'
import dayjs from 'dayjs'
import {
  confirmDraftApi,
  getDraftApi,
  listDraftsApi,
  rejectDraftApi,
  type ConfirmResult,
  type Draft,
  type DraftDetail
} from '@/api/assistant'

const STATUS_LABEL: Record<string, string> = {
  pending: '待审',
  confirmed: '已确认',
  rejected: '已驳回',
  expired: '已过期',
  stale: '依据已变'
}

const STATUS_TYPE: Record<string, string> = {
  pending: 'warning',
  confirmed: 'success',
  rejected: 'info',
  expired: 'info',
  stale: 'danger'
}

const loading = ref(false)
const rows = ref<Draft[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const statusFilter = ref<string>('pending')

const drawerVisible = ref(false)
const detail = ref<DraftDetail>()
const detailLoading = ref(false)

const confirmResult = ref<ConfirmResult>()
const confirmLoading = ref(false)
const rejectComment = ref('')

const statusText = (status: string) => STATUS_LABEL[status] ?? status

const load = async () => {
  loading.value = true
  try {
    const res = await listDraftsApi({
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

onMounted(load)

const switchStatus = async (value: string) => {
  statusFilter.value = value
  page.value = 1
  await load()
}

const openDraft = async (row: Draft) => {
  drawerVisible.value = true
  confirmResult.value = undefined
  rejectComment.value = ''
  detailLoading.value = true
  try {
    const res = await getDraftApi(row.id)
    detail.value = res.data
  } finally {
    detailLoading.value = false
  }
}

const newIdempotencyKey = (): string => {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) return crypto.randomUUID()
  return `idem-${Date.now()}-${Math.random().toString(16).slice(2)}`
}

/** 只提交 version + 幂等键；金额和明细一律以后端重算为准 */
const doConfirm = async () => {
  if (!detail.value) return
  const current = detail.value

  const ok = await ElMessageBox.confirm(
    '确认后将生成一张采购申请草稿（不提交审批）。金额以后端重算为准。',
    '确认这份草稿？',
    { type: 'warning', confirmButtonText: '确认落库', cancelButtonText: '再想想' }
  )
    .then(() => true)
    .catch(() => false)
  if (!ok) return

  confirmLoading.value = true
  try {
    const res = await confirmDraftApi(current.id, {
      version: current.version,
      idempotency_key: newIdempotencyKey()
    })
    confirmResult.value = res.data
    ElMessage.success(`已生成 ${res.data.request_no}`)
    await load()
    await openDraftRow(current.id)
  } finally {
    confirmLoading.value = false
  }
}

const openDraftRow = async (id: number) => {
  detailLoading.value = true
  try {
    const res = await getDraftApi(id)
    detail.value = res.data
  } finally {
    detailLoading.value = false
  }
}

const doReject = async () => {
  if (!detail.value) return
  const reason = rejectComment.value.trim()

  const ok = await ElMessageBox.confirm('驳回后这份草稿不能再确认，需要重新生成。', '确认驳回？', {
    type: 'warning',
    confirmButtonText: '驳回',
    cancelButtonText: '取消'
  })
    .then(() => true)
    .catch(() => false)
  if (!ok) return

  await rejectDraftApi(detail.value.id, { comment: reason || undefined })
  ElMessage.success('已驳回')
  await load()
  await openDraftRow(detail.value.id)
}

const canAct = computed(() => detail.value?.status === 'pending')
const payload = computed(() => detail.value?.payload)
const changes = computed(() => (detail.value?.changes ?? []).flat())
const basis = computed(() => detail.value?.basis ?? [])

const money = (value: unknown) => {
  const num = Number(value ?? 0)
  return Number.isFinite(num) ? num.toFixed(2) : String(value ?? '')
}
</script>

<template>
  <div class="drafts">
    <div class="drafts__bar">
      <div class="drafts__tabs">
        <ElButton
          v-for="item in [
            { key: 'pending', label: '待审' },
            { key: 'confirmed', label: '已确认' },
            { key: 'rejected', label: '已驳回' },
            { key: '', label: '全部' }
          ]"
          :key="item.key"
          size="small"
          :type="statusFilter === item.key ? 'primary' : 'default'"
          @click="switchStatus(item.key)"
        >
          {{ item.label }}
        </ElButton>
      </div>
      <span class="drafts__tip">草稿只由 AI 生成；确认后才是业务单据，且仍需人工提交审批</span>
    </div>

    <ElTable v-loading="loading" :data="rows" size="default" border>
      <ElTableColumn prop="id" label="#" width="70" />
      <ElTableColumn label="类型" width="120">
        <template #default="{ row }">{{ row.draft_type }}</template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="100">
        <template #default="{ row }">
          <ElTag :type="STATUS_TYPE[row.status] as never" size="small">
            {{ statusText(row.status) }}
          </ElTag>
        </template>
      </ElTableColumn>
      <ElTableColumn label="供应商" min-width="150">
        <template #default="{ row }">{{ row.payload?.supplier_name }}</template>
      </ElTableColumn>
      <ElTableColumn label="明细" width="90" align="center">
        <template #default="{ row }">{{ row.payload?.items?.length ?? 0 }} 行</template>
      </ElTableColumn>
      <ElTableColumn label="金额" width="120" align="right">
        <template #default="{ row }">{{
          money(row.amount_hint ?? row.payload?.total_amount)
        }}</template>
      </ElTableColumn>
      <ElTableColumn label="版本" width="70" align="center">
        <template #default="{ row }">v{{ row.version }}</template>
      </ElTableColumn>
      <ElTableColumn label="过期时间" width="150">
        <template #default="{ row }">
          {{ row.expires_at ? dayjs(row.expires_at).format('MM-DD HH:mm') : '—' }}
        </template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="110" fixed="right">
        <template #default="{ row }">
          <ElButton link type="primary" size="small" @click="openDraft(row)">查看</ElButton>
        </template>
      </ElTableColumn>
      <template #empty>
        <ElEmpty description="没有符合条件的草稿——先去助手浮层问一句试试" :image-size="80" />
      </template>
    </ElTable>

    <div class="drafts__pager">
      <ElPagination
        v-model:current-page="page"
        :page-size="pageSize"
        :total="total"
        layout="total, prev, pager, next"
        @current-change="load"
      />
    </div>

    <ElDrawer v-model="drawerVisible" title="草稿详情" size="620px">
      <div v-loading="detailLoading">
        <template v-if="detail">
          <ElAlert
            v-if="confirmResult"
            type="success"
            :closable="false"
            show-icon
            class="drafts__alert"
          >
            <template #title>
              已生成采购申请 <b>{{ confirmResult.request_no }}</b>（{{
                confirmResult.approval_status
              }}）， 金额 {{ money(confirmResult.total_amount) }}
            </template>
            {{ confirmResult.note }}
          </ElAlert>

          <ElAlert
            v-else-if="detail.status === 'stale'"
            type="error"
            :closable="false"
            show-icon
            class="drafts__alert"
            title="依据已变化（库存或价格被改过），这份草稿不能再确认，请重新生成"
          />
          <ElAlert
            v-else-if="detail.status === 'expired'"
            type="warning"
            :closable="false"
            show-icon
            class="drafts__alert"
            title="草稿已过期，需要重新生成"
          />

          <ElDescriptions :column="2" border size="small">
            <ElDescriptionsItem label="草稿">#{{ detail.id }}</ElDescriptionsItem>
            <ElDescriptionsItem label="状态">
              <ElTag :type="STATUS_TYPE[detail.status] as never" size="small">
                {{ statusText(detail.status) }}
              </ElTag>
            </ElDescriptionsItem>
            <ElDescriptionsItem label="版本">v{{ detail.version }}</ElDescriptionsItem>
            <ElDescriptionsItem label="AI 动作">#{{ detail.action_id }}</ElDescriptionsItem>
            <ElDescriptionsItem label="供应商">
              {{ payload?.supplier_name }}
            </ElDescriptionsItem>
            <ElDescriptionsItem label="合计">
              {{ money(payload?.total_amount) }}
            </ElDescriptionsItem>
            <ElDescriptionsItem label="生成时间">
              {{ detail.created_at ? dayjs(detail.created_at).format('YYYY-MM-DD HH:mm:ss') : '—' }}
            </ElDescriptionsItem>
            <ElDescriptionsItem label="依据快照">
              {{
                detail.snapshot_taken_at ? dayjs(detail.snapshot_taken_at).format('HH:mm:ss') : '—'
              }}
            </ElDescriptionsItem>
            <ElDescriptionsItem label="采购理由" :span="2">
              {{ payload?.reason }}
            </ElDescriptionsItem>
          </ElDescriptions>

          <h4 class="drafts__h4">明细</h4>
          <ElTable :data="payload?.items ?? []" size="small" border>
            <ElTableColumn prop="item_code" label="编码" width="90" />
            <ElTableColumn prop="item_name" label="物料" show-overflow-tooltip />
            <ElTableColumn prop="qty" label="数量" width="90" align="right" />
            <ElTableColumn prop="unit_price" label="单价" width="90" align="right" />
            <ElTableColumn prop="amount" label="小计" width="100" align="right" />
          </ElTable>

          <h4 class="drafts__h4">依据（每条都能点回具体表与字段）</h4>
          <ul class="drafts__basis">
            <li v-for="(item, index) in basis" :key="`${item.ref}-${index}`">
              <ElTag size="small" effect="plain">{{ item.type }}</ElTag>
              <span>{{ item.label }}</span>
              <code>{{ item.ref }}</code>
            </li>
            <li v-if="basis.length === 0" class="drafts__muted">没有依据记录</li>
          </ul>

          <template v-if="changes.length > 0">
            <h4 class="drafts__h4">修改记录（字段级 diff）</h4>
            <ElTable :data="changes" size="small" border>
              <ElTableColumn prop="path" label="字段" width="180" />
              <ElTableColumn label="之前" min-width="120">
                <template #default="{ row }">{{ row.before ?? '—' }}</template>
              </ElTableColumn>
              <ElTableColumn label="之后" min-width="120">
                <template #default="{ row }">{{ row.after ?? '—' }}</template>
              </ElTableColumn>
              <ElTableColumn label="类型" width="90">
                <template #default="{ row }">
                  <ElTag size="small" effect="plain">{{ row.kind }}</ElTag>
                </template>
              </ElTableColumn>
            </ElTable>
          </template>

          <template v-if="canAct">
            <h4 class="drafts__h4">人工处置</h4>
            <ElInput
              v-model="rejectComment"
              placeholder="驳回理由（可选）"
              maxlength="120"
              class="drafts__reject-input"
            />
            <div class="drafts__actions">
              <ElButton type="primary" :loading="confirmLoading" @click="doConfirm">
                确认落库
              </ElButton>
              <ElButton type="danger" plain @click="doReject">驳回</ElButton>
              <span class="drafts__muted">确认只提交 version + 幂等键，金额由后端重算</span>
            </div>
          </template>
        </template>
      </div>
    </ElDrawer>
  </div>
</template>

<style lang="less" scoped>
.drafts {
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

  &__pager {
    display: flex;
    justify-content: flex-end;
    margin-top: 12px;
  }

  &__alert {
    margin-bottom: 12px;
  }

  &__h4 {
    margin: 20px 0 8px;
    font-size: 14px;
  }

  &__basis {
    padding: 0;
    margin: 0;
    list-style: none;

    li {
      display: flex;
      align-items: center;
      gap: 8px;
      padding: 6px 0;
      font-size: 13px;
      border-bottom: 1px dashed var(--el-border-color-lighter);
    }

    code {
      margin-left: auto;
      font-size: 12px;
      color: var(--el-text-color-placeholder);
    }
  }

  &__muted {
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }

  &__reject-input {
    margin-bottom: 12px;
  }

  &__actions {
    display: flex;
    align-items: center;
    gap: 12px;
  }
}
</style>
