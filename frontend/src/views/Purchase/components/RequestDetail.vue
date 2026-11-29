<script setup lang="ts">
import { computed } from 'vue'
import {
  ElAlert,
  ElButton,
  ElDescriptions,
  ElDescriptionsItem,
  ElInput,
  ElTable,
  ElTableColumn,
  ElTag
} from 'element-plus'
import dayjs from 'dayjs'
import type { PurchaseRequest } from '@/api/purchase'
import type { ItemInfo, SupplierInfo } from '@/api/masterdata'

const props = defineProps<{
  request?: PurchaseRequest
  itemMap: Record<number, ItemInfo>
  supplierMap: Record<number, SupplierInfo>
  canApprove: boolean
  isOwner: boolean
  comment: string
}>()

const emit = defineEmits<{
  act: [name: 'submit' | 'cancel' | 'delete' | 'reopen' | 'approve' | 'reject']
  'update:comment': [value: string]
}>()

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

const status = computed(() => props.request?.approval_status ?? 'draft')
const supplierName = computed(() =>
  props.request
    ? (props.supplierMap[props.request.supplier_id]?.name ?? `#${props.request.supplier_id}`)
    : ''
)

const money = (value: unknown) => Number(value ?? 0).toFixed(2)
const time = (value: string | null) => (value ? dayjs(value).format('YYYY-MM-DD HH:mm') : '—')

const lines = computed(() =>
  (props.request?.items ?? []).map((line) => {
    const item = props.itemMap[line.item_id]
    return {
      ...line,
      code: item?.code ?? `#${line.item_id}`,
      name: item?.name ?? '',
      unit: item?.unit ?? ''
    }
  })
)

/** 只有草稿能提交/删除；待审批能取消；已驳回能退回草稿。都要求「本人或超管」 */
const canSubmit = computed(() => status.value === 'draft' && props.isOwner)
const canDelete = computed(() => status.value === 'draft' && props.isOwner)
const canCancel = computed(() => status.value === 'pending' && props.isOwner)
const canReopen = computed(() => status.value === 'rejected' && props.isOwner)
const canReview = computed(() => status.value === 'pending' && props.canApprove)
</script>

<template>
  <div v-if="request" class="rd">
    <ElDescriptions :column="2" border size="small">
      <ElDescriptionsItem label="单号">{{ request.no }}</ElDescriptionsItem>
      <ElDescriptionsItem label="审批状态">
        <ElTag :type="STATUS_TYPE[request.approval_status] as never" size="small">
          {{ STATUS_LABEL[request.approval_status] ?? request.approval_status }}
        </ElTag>
      </ElDescriptionsItem>
      <ElDescriptionsItem label="供应商">{{ supplierName }}</ElDescriptionsItem>
      <ElDescriptionsItem label="金额">{{ money(request.total_amount) }}</ElDescriptionsItem>
      <ElDescriptionsItem label="收货状态">
        {{ RECEIPT_LABEL[request.receipt_status] ?? request.receipt_status }}
      </ElDescriptionsItem>
      <ElDescriptionsItem label="版本">v{{ request.version }}</ElDescriptionsItem>
      <ElDescriptionsItem label="创建时间">{{ time(request.created_at) }}</ElDescriptionsItem>
      <ElDescriptionsItem label="提交时间">{{ time(request.submitted_at) }}</ElDescriptionsItem>
      <ElDescriptionsItem label="审批时间">{{ time(request.approved_at) }}</ElDescriptionsItem>
      <ElDescriptionsItem label="取消时间">{{ time(request.cancelled_at) }}</ElDescriptionsItem>
      <ElDescriptionsItem label="申请理由" :span="2">
        {{ request.reason || '—' }}
      </ElDescriptionsItem>
      <ElDescriptionsItem v-if="request.source_draft_id" label="来源" :span="2">
        AI 草稿 #{{ request.source_draft_id }}（经人确认后生成，AI 不直接写这张单）
      </ElDescriptionsItem>
    </ElDescriptions>

    <ElAlert
      v-if="request.need_second_level && request.approval_status === 'pending'"
      type="warning"
      :closable="false"
      show-icon
      class="rd__alert"
      title="金额超过 5000，需要二级审批"
    />

    <h4 class="rd__h4">明细</h4>
    <ElTable :data="lines" size="small" border>
      <ElTableColumn prop="line_no" label="#" width="60" />
      <ElTableColumn prop="code" label="编码" width="100" />
      <ElTableColumn prop="name" label="物料" show-overflow-tooltip />
      <ElTableColumn label="数量" width="110" align="right">
        <template #default="{ row }">{{ Number(row.qty).toFixed(3) }} {{ row.unit }}</template>
      </ElTableColumn>
      <ElTableColumn label="单价" width="100" align="right">
        <template #default="{ row }">{{ Number(row.unit_price).toFixed(4) }}</template>
      </ElTableColumn>
      <ElTableColumn label="小计" width="110" align="right">
        <template #default="{ row }">{{ money(row.amount) }}</template>
      </ElTableColumn>
      <ElTableColumn prop="remark" label="备注" show-overflow-tooltip />
    </ElTable>

    <div v-if="canSubmit || canDelete || canCancel || canReopen || canReview" class="rd__actions">
      <ElInput
        v-if="canReview || canCancel"
        :model-value="comment"
        class="rd__comment"
        placeholder="审批/取消意见（可选，会记进记录）"
        @update:model-value="(value: string) => emit('update:comment', value)"
      />
      <div class="rd__buttons">
        <ElButton v-if="canSubmit" type="primary" @click="emit('act', 'submit')">提交审批</ElButton>
        <ElButton v-if="canDelete" type="danger" plain @click="emit('act', 'delete')"
          >删除草稿</ElButton
        >
        <ElButton v-if="canCancel" type="warning" plain @click="emit('act', 'cancel')"
          >取消申请</ElButton
        >
        <ElButton v-if="canReopen" plain @click="emit('act', 'reopen')">退回草稿</ElButton>
        <ElButton v-if="canReview" type="success" @click="emit('act', 'approve')"
          >审批通过</ElButton
        >
        <ElButton v-if="canReview" type="danger" plain @click="emit('act', 'reject')"
          >驳回</ElButton
        >
      </div>
      <span class="rd__hint"
        >所有动作都带 version：别人先改了你的单，服务端会返回 409 而不是静默覆盖</span
      >
    </div>
  </div>
</template>

<style lang="less" scoped>
.rd {
  &__alert {
    margin-top: 12px;
  }

  &__h4 {
    margin: 20px 0 8px;
    font-size: 14px;
  }

  &__actions {
    display: flex;
    flex-direction: column;
    gap: 10px;
    margin-top: 18px;
  }

  &__buttons {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
  }

  &__hint {
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }
}
</style>
