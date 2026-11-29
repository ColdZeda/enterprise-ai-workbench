<script setup lang="ts">
import { onMounted, ref } from 'vue'
import {
  ElButton,
  ElEmpty,
  ElPagination,
  ElTable,
  ElTableColumn,
  ElTag,
  ElTooltip
} from 'element-plus'
import dayjs from 'dayjs'
import { listActionsApi, type ActionItem } from '@/api/assistant'

const loading = ref(false)
const rows = ref<ActionItem[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)

const load = async () => {
  loading.value = true
  try {
    const res = await listActionsApi({ page: page.value, page_size: pageSize.value })
    rows.value = res.data?.items ?? []
    total.value = res.data?.total ?? 0
  } finally {
    loading.value = false
  }
}

onMounted(load)

const statusType = (status: string) => {
  if (status === 'succeeded') return 'success'
  if (status === 'failed') return 'danger'
  return 'info'
}

const policyType = (policy: string) => {
  if (policy === 'read') return 'info'
  if (policy === 'draft') return 'warning'
  return 'danger'
}

const pretty = (value: unknown) => {
  if (value === null || value === undefined) return '—'
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return String(value)
  }
}
</script>

<template>
  <div class="acts">
    <div class="acts__bar">
      <span class="acts__tip">
        每一次 AI 调用都落在这里：工具名、策略档、参数、结果、耗时、降级原因。
        <b>这是一条只能看、不能改的账</b>
      </span>
      <ElButton size="small" @click="load">刷新</ElButton>
    </div>

    <ElTable v-loading="loading" :data="rows" size="default" border>
      <ElTableColumn type="expand">
        <template #default="{ row }">
          <div class="acts__expand">
            <div class="acts__expand-col">
              <h5>参数</h5>
              <pre>{{ pretty(row.args) }}</pre>
            </div>
            <div class="acts__expand-col">
              <h5>结果</h5>
              <pre>{{ pretty(row.result) }}</pre>
            </div>
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn prop="id" label="#" width="70" />
      <ElTableColumn prop="tool_name" label="工具" min-width="180">
        <template #default="{ row }">
          <code>{{ row.tool_name }}</code>
        </template>
      </ElTableColumn>
      <ElTableColumn label="策略" width="90">
        <template #default="{ row }">
          <ElTag :type="policyType(row.policy) as never" size="small" effect="plain">
            {{ row.policy }}
          </ElTag>
        </template>
      </ElTableColumn>
      <ElTableColumn label="结果" width="100">
        <template #default="{ row }">
          <ElTag :type="statusType(row.execution_status) as never" size="small">
            {{ row.execution_status }}
          </ElTag>
        </template>
      </ElTableColumn>
      <ElTableColumn label="来源" width="150">
        <template #default="{ row }">
          <span>{{ row.provider ?? '—' }}</span>
          <ElTooltip v-if="row.fallback_reason" :content="`降级原因：${row.fallback_reason}`">
            <ElTag size="small" type="warning" effect="plain" class="acts__fallback">
              {{ row.fallback_reason }}
            </ElTag>
          </ElTooltip>
        </template>
      </ElTableColumn>
      <ElTableColumn label="token" width="120" align="right">
        <template #default="{ row }">
          {{ row.prompt_tokens }} + {{ row.completion_tokens }}
        </template>
      </ElTableColumn>
      <ElTableColumn label="耗时" width="90" align="right">
        <template #default="{ row }">{{ row.cost_ms ?? 0 }} ms</template>
      </ElTableColumn>
      <ElTableColumn label="时间" width="150">
        <template #default="{ row }">
          {{ row.created_at ? dayjs(row.created_at).format('MM-DD HH:mm:ss') : '—' }}
        </template>
      </ElTableColumn>
      <template #empty>
        <ElEmpty description="还没有 AI 动作——去问一句就有了" :image-size="80" />
      </template>
    </ElTable>

    <div class="acts__pager">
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
.acts {
  padding: 16px;

  &__bar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 12px;
  }

  &__tip {
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }

  &__fallback {
    margin-left: 6px;
  }

  &__expand {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 12px;
    padding: 8px 16px;

    h5 {
      margin: 0 0 6px;
      font-size: 12px;
      color: var(--el-text-color-secondary);
    }

    pre {
      max-height: 260px;
      padding: 10px;
      margin: 0;
      overflow: auto;
      font-size: 12px;
      line-height: 1.6;
      background: var(--el-fill-color-light);
      border-radius: 6px;
    }
  }

  &__pager {
    display: flex;
    justify-content: flex-end;
    margin-top: 12px;
  }
}
</style>
