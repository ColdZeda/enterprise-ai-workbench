<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElCard, ElEmpty, ElSkeleton, ElTag, ElButton, ElTable, ElTableColumn } from 'element-plus'
import dayjs from 'dayjs'
import { useUserStore } from '@/store/modules/user'
import { getLowStockApi, type ItemInfo } from '@/api/inventory'
import { listPayablesApi } from '@/api/finance'
import { listRequestsApi } from '@/api/purchase'
import { listDraftsApi, listActionsApi, type ActionItem } from '@/api/assistant'

const userStore = useUserStore()

const loading = ref(true)

const lowStock = ref<ItemInfo[]>([])
const pendingDrafts = ref(0)
const pendingApprovals = ref(0)
const overduePayables = ref(0)
const recentActions = ref<ActionItem[]>([])

const greeting = computed(() => {
  const hour = dayjs().hour()
  if (hour < 6) return '夜深了'
  if (hour < 12) return '早上好'
  if (hour < 18) return '下午好'
  return '晚上好'
})

const name = computed(() => userStore.getUserInfo?.real_name || userStore.getUserInfo?.username)

const scopeText = computed(() => {
  // 与后端 app/core/scope.py 一致：3=全企业 2=本部门 1=本人
  switch (userStore.dataScope) {
    case 1:
      return '只能看自己的单据'
    case 2:
      return '只看本部门'
    case 3:
      return '全企业'
    default:
      return '未知范围'
  }
})

const canStock = computed(() => userStore.hasMenu('inv:stock'))
const canPurchase = computed(() => userStore.hasMenu('purchase:request'))
const canPayable = computed(() => userStore.hasMenu('fin:payable'))
const canAssistant = computed(() => userStore.hasMenu('workbench:todo'))

/** 每个块只在有权限时才请求——没权限的接口会 403，不该让用户看到红条 */
const load = async () => {
  loading.value = true
  try {
    const tasks: Promise<unknown>[] = []

    if (canStock.value) {
      tasks.push(
        getLowStockApi()
          .then((res) => {
            lowStock.value = res.data ?? []
          })
          .catch(() => {})
      )
    }

    if (canPurchase.value) {
      tasks.push(
        listDraftsApi({ status: 'pending', page: 1, page_size: 1 })
          .then((res) => {
            pendingDrafts.value = res.data?.total ?? 0
          })
          .catch(() => {}),
        listRequestsApi({ approval_status: 'pending', page: 1, page_size: 1 })
          .then((res) => {
            pendingApprovals.value = res.data?.total ?? 0
          })
          .catch(() => {})
      )
    }

    if (canPayable.value) {
      tasks.push(
        listPayablesApi({ page: 1, page_size: 100 })
          .then((res) => {
            const today = dayjs().format('YYYY-MM-DD')
            overduePayables.value = (res.data?.items ?? []).filter(
              (row) => row.status !== 'paid' && row.due_date < today
            ).length
          })
          .catch(() => {})
      )
    }

    if (canAssistant.value) {
      tasks.push(
        listActionsApi({ page: 1, page_size: 5 })
          .then((res) => {
            recentActions.value = res.data?.items ?? []
          })
          .catch(() => {})
      )
    }

    await Promise.allSettled(tasks)
  } finally {
    loading.value = false
  }
}

onMounted(load)

const statusTag = (status: string) => {
  if (status === 'succeeded') return 'success'
  if (status === 'failed') return 'danger'
  return 'info'
}
</script>

<template>
  <div class="wb">
    <div class="wb__hero">
      <div>
        <h2>{{ greeting }}，{{ name }}</h2>
        <p>
          数据范围：<b>{{ scopeText }}</b> · 菜单 {{ userStore.menuCodes.length }} 项 · AI
          只读与草稿，不会直接改业务表
        </p>
      </div>
      <ElButton v-if="canPurchase" type="primary" plain @click="$router.push('/ai/drafts')">
        打开待审草稿箱
      </ElButton>
    </div>

    <ElSkeleton :loading="loading" animated :rows="4">
      <template #default>
        <div class="wb__stats">
          <div v-if="canStock" class="wb__stat wb__stat--warn">
            <span class="wb__num">{{ lowStock.length }}</span>
            <span class="wb__label">物料低于安全线</span>
          </div>
          <div v-if="canPurchase" class="wb__stat">
            <span class="wb__num">{{ pendingDrafts }}</span>
            <span class="wb__label">待审 AI 草稿</span>
          </div>
          <div v-if="canPurchase" class="wb__stat">
            <span class="wb__num">{{ pendingApprovals }}</span>
            <span class="wb__label">提交待审批</span>
          </div>
          <div v-if="canPayable" class="wb__stat wb__stat--danger">
            <span class="wb__num">{{ overduePayables }}</span>
            <span class="wb__label">逾期应付</span>
          </div>
        </div>

        <div class="wb__cols">
          <ElCard v-if="canStock" shadow="never" class="wb__card">
            <template #header>
              <div class="wb__card-head">
                <span>该补货了</span>
                <ElTag size="small" type="warning">{{ lowStock.length }}</ElTag>
              </div>
            </template>
            <ElEmpty
              v-if="lowStock.length === 0"
              description="暂无低于安全线的物料"
              :image-size="70"
            />
            <ElTable v-else :data="lowStock" size="small" max-height="280">
              <ElTableColumn prop="code" label="编码" width="90" />
              <ElTableColumn prop="name" label="物料" show-overflow-tooltip />
              <ElTableColumn prop="stock_num" label="库存" width="80" align="right" />
              <ElTableColumn prop="safety_stock" label="安全线" width="80" align="right" />
            </ElTable>
          </ElCard>

          <ElCard v-if="canAssistant" shadow="never" class="wb__card">
            <template #header>
              <div class="wb__card-head">
                <span>最近 AI 动作</span>
                <ElButton link type="primary" size="small" @click="$router.push('/ai/actions')">
                  全部
                </ElButton>
              </div>
            </template>
            <ElEmpty
              v-if="recentActions.length === 0"
              description="还没有 AI 动作记录"
              :image-size="70"
            />
            <ul v-else class="wb__actions">
              <li v-for="row in recentActions" :key="row.id">
                <ElTag :type="statusTag(row.execution_status)" size="small" effect="light">
                  {{ row.execution_status }}
                </ElTag>
                <span class="wb__action-name">{{ row.tool_name }}</span>
                <span class="wb__action-meta">
                  {{ row.provider
                  }}<template v-if="row.fallback_reason">/{{ row.fallback_reason }}</template> ·
                  {{ row.cost_ms ?? 0 }}ms
                </span>
                <span class="wb__action-time">{{
                  dayjs(row.created_at).format('MM-DD HH:mm')
                }}</span>
              </li>
            </ul>
          </ElCard>
        </div>
      </template>
    </ElSkeleton>
  </div>
</template>

<style lang="less" scoped>
.wb {
  padding: 16px;

  &__hero {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    padding: 20px 24px;
    margin-bottom: 16px;
    background: var(--el-bg-color);
    border-radius: 8px;

    h2 {
      margin: 0 0 6px;
      font-size: 20px;
    }

    p {
      margin: 0;
      font-size: 13px;
      color: var(--el-text-color-secondary);
    }
  }

  &__stats {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
    gap: 12px;
    margin-bottom: 16px;
  }

  &__stat {
    display: flex;
    flex-direction: column;
    padding: 18px 20px;
    background: var(--el-bg-color);
    border-radius: 8px;
    border-left: 3px solid var(--el-color-primary);

    &--warn {
      border-left-color: var(--el-color-warning);
    }

    &--danger {
      border-left-color: var(--el-color-danger);
    }
  }

  &__num {
    font-size: 26px;
    font-weight: 600;
    line-height: 1.2;
  }

  &__label {
    margin-top: 4px;
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }

  &__cols {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(340px, 1fr));
    gap: 12px;
  }

  &__card {
    border-radius: 8px;
  }

  &__card-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    font-weight: 600;
  }

  &__actions {
    padding: 0;
    margin: 0;
    list-style: none;

    li {
      display: flex;
      align-items: center;
      gap: 8px;
      padding: 8px 0;
      font-size: 13px;
      border-bottom: 1px dashed var(--el-border-color-lighter);

      &:last-child {
        border-bottom: none;
      }
    }
  }

  &__action-name {
    font-family: var(--el-font-family-mono, monospace);
  }

  &__action-meta {
    color: var(--el-text-color-secondary);
    font-size: 12px;
  }

  &__action-time {
    margin-left: auto;
    color: var(--el-text-color-placeholder);
    font-size: 12px;
  }
}
</style>
