<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  ElButton,
  ElDrawer,
  ElEmpty,
  ElInput,
  ElPagination,
  ElSwitch,
  ElTable,
  ElTableColumn,
  ElTag
} from 'element-plus'
import dayjs from 'dayjs'
import { listItemsApi, type ItemInfo } from '@/api/masterdata'
import { listMovementsApi, type MovementInfo } from '@/api/inventory'
import { DataIO } from '@/components/DataIO'
import { useUserStore } from '@/store/modules/user'

const userStore = useUserStore()
/** 页面准入是 `inv:stock`，导入导出跟的是主数据的 `md:item`——两个码，不借 */
const canImport = computed(() => userStore.hasMenu('md:item'))
const exportParams = () => ({
  keyword: keyword.value.trim() || undefined,
  below_safety: onlyBelow.value || undefined
})
const importHint =
  '必填：物料编码、物料名称；编码只能含字母 / 数字 / 下划线 / 连字符。库存数量不在此表内（只能由收货、撤销累加）。'

const loading = ref(false)
const keyword = ref('')
const onlyBelow = ref(false)
const rows = ref<ItemInfo[]>([])
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)

const drawerVisible = ref(false)
const current = ref<ItemInfo>()
const movements = ref<MovementInfo[]>([])
const movementLoading = ref(false)
const movementPage = ref(1)
const movementTotal = ref(0)

const belowCount = computed(
  () => rows.value.filter((row) => Number(row.stock_num) < Number(row.safety_stock)).length
)

const isBelow = (row: ItemInfo) => Number(row.stock_num) < Number(row.safety_stock)
const num = (value: unknown, digits = 3) => Number(value ?? 0).toFixed(digits)

const load = async () => {
  loading.value = true
  try {
    const res = await listItemsApi({
      page: page.value,
      page_size: pageSize.value,
      keyword: keyword.value.trim() || undefined,
      below_safety: onlyBelow.value || undefined
    })
    rows.value = res.data?.items ?? []
    total.value = res.data?.total ?? 0
  } finally {
    loading.value = false
  }
}

onMounted(load)

const search = async () => {
  page.value = 1
  await load()
}

const openMovements = async (row: ItemInfo) => {
  current.value = row
  drawerVisible.value = true
  movementPage.value = 1
  await loadMovements()
}

const loadMovements = async () => {
  if (!current.value) return
  movementLoading.value = true
  try {
    const res = await listMovementsApi({
      item_id: current.value.id,
      page: movementPage.value,
      page_size: 20
    })
    movements.value = res.data?.items ?? []
    movementTotal.value = res.data?.total ?? 0
  } finally {
    movementLoading.value = false
  }
}

const TYPE_LABEL: Record<string, string> = {
  in: '收货入库',
  out: '出库',
  reverse: '撤销回滚',
  adjust: '盘点调整'
}

const typeLabel = (type: string) => TYPE_LABEL[type] ?? type
</script>

<template>
  <div class="stock">
    <div class="stock__bar">
      <div class="stock__filters">
        <ElInput
          v-model="keyword"
          placeholder="按编码或名称搜索物料"
          clearable
          style="width: 240px"
          @keyup.enter="search"
          @clear="search"
        />
        <ElSwitch v-model="onlyBelow" active-text="只看低于安全线" @change="search" />
        <ElButton size="small" @click="search">查询</ElButton>
      </div>
      <div class="stock__actions">
        <DataIO
          v-if="canImport"
          kind="item"
          :export-params="exportParams"
          :hint="importHint"
          @imported="load"
        />
        <span class="stock__tip">
          本页有
          <b class="stock__warn">{{ belowCount }}</b>
          个物料低于安全线；库存由收货/撤销的流水累加，不直接改
        </span>
      </div>
    </div>

    <ElTable v-loading="loading" :data="rows" size="default" border @row-click="openMovements">
      <ElTableColumn prop="code" label="编码" width="110" />
      <ElTableColumn prop="name" label="物料" min-width="160" show-overflow-tooltip />
      <ElTableColumn prop="unit" label="单位" width="70" />
      <ElTableColumn label="库存" width="120" align="right">
        <template #default="{ row }">
          <span :class="{ stock__warn: isBelow(row) }">{{ num(row.stock_num) }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="安全线" width="110" align="right">
        <template #default="{ row }">{{ num(row.safety_stock) }}</template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="110">
        <template #default="{ row }">
          <ElTag v-if="isBelow(row)" type="warning" size="small">低于安全线</ElTag>
          <ElTag v-else type="success" size="small" effect="plain">正常</ElTag>
        </template>
      </ElTableColumn>
      <ElTableColumn label="采购价" width="110" align="right">
        <template #default="{ row }">{{ num(row.purchase_price, 4) }}</template>
      </ElTableColumn>
      <ElTableColumn label="操作" width="110" fixed="right">
        <template #default="{ row }">
          <ElButton link type="primary" size="small" @click.stop="openMovements(row)"
            >看流水</ElButton
          >
        </template>
      </ElTableColumn>
      <template #empty>
        <ElEmpty description="没有符合条件的物料" :image-size="80" />
      </template>
    </ElTable>

    <div class="stock__pager">
      <ElPagination
        v-model:current-page="page"
        :page-size="pageSize"
        :total="total"
        layout="total, prev, pager, next"
        @current-change="load"
      />
    </div>

    <ElDrawer v-model="drawerVisible" :title="`库存流水 · ${current?.code ?? ''}`" size="680px">
      <div v-loading="movementLoading">
        <ElEmpty v-if="movements.length === 0" description="这个物料还没有流水" :image-size="70" />
        <template v-else>
          <ElTable :data="movements" size="small" border>
            <ElTableColumn label="类型" width="110">
              <template #default="{ row }">{{ typeLabel(row.type) }}</template>
            </ElTableColumn>
            <ElTableColumn label="数量" width="110" align="right">
              <template #default="{ row }">{{ num(row.qty) }}</template>
            </ElTableColumn>
            <ElTableColumn label="变动前" width="110" align="right">
              <template #default="{ row }">{{ num(row.before_qty) }}</template>
            </ElTableColumn>
            <ElTableColumn label="变动后" width="110" align="right">
              <template #default="{ row }">
                <b>{{ num(row.after_qty) }}</b>
              </template>
            </ElTableColumn>
            <ElTableColumn label="来源" min-width="130">
              <template #default="{ row }">
                {{ row.ref_type ?? '—' }}<template v-if="row.ref_id"> #{{ row.ref_id }}</template>
              </template>
            </ElTableColumn>
            <ElTableColumn label="时间" width="150">
              <template #default="{ row }">{{
                dayjs(row.created_at).format('MM-DD HH:mm')
              }}</template>
            </ElTableColumn>
          </ElTable>
          <div class="stock__pager">
            <ElPagination
              v-model:current-page="movementPage"
              :page-size="20"
              :total="movementTotal"
              layout="total, prev, pager, next"
              @current-change="loadMovements"
            />
          </div>
        </template>
      </div>
    </ElDrawer>
  </div>
</template>

<style lang="less" scoped>
.stock {
  padding: 16px;

  &__bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 12px;
  }

  &__filters {
    display: flex;
    align-items: center;
    gap: 12px;
  }

  &__actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 12px;
  }

  &__tip {
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }

  &__warn {
    color: var(--el-color-warning);
    font-weight: 600;
  }

  &__pager {
    display: flex;
    justify-content: flex-end;
    margin-top: 12px;
  }
}
</style>
