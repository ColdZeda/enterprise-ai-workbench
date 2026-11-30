<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import {
  ElButton,
  ElCard,
  ElDialog,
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
  ElTag,
  ElDatePicker
} from 'element-plus'

import {
  cancelWorkOrderApi,
  completeWorkOrderApi,
  createWorkOrderApi,
  listWorkOrdersApi,
  startWorkOrderApi,
  WORK_ORDER_STATUS_OPTIONS,
  type WorkOrderInfo
} from '@/api/prod'
import { listItemsApi, type ItemInfo } from '@/api/masterdata'

const loading = ref(false)
const rows = ref<WorkOrderInfo[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const status = ref('')
const keyword = ref('')

const items = ref<ItemInfo[]>([])

const createVisible = ref(false)
const submitting = ref(false)
const form = reactive({
  item_id: undefined as number | undefined,
  produce_num: 1,
  plan_finish_date: '' as string,
  remark: ''
})

/** 状态值照抄后端 CHECK 约束（AGENTS §6 #1） */
const STATUS_TAG: Record<string, 'info' | 'primary' | 'success' | 'warning'> = {
  pending: 'info',
  in_progress: 'primary',
  done: 'success',
  cancelled: 'warning'
}

const canComplete = (row: WorkOrderInfo) => row.status === 'pending' || row.status === 'in_progress'
const canStart = (row: WorkOrderInfo) => row.status === 'pending'

function num(value: number | string) {
  return Number(value)
}

async function loadList() {
  loading.value = true
  try {
    const res = await listWorkOrdersApi({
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

async function loadItems() {
  // 后端 page_size 上限是 100（`Query(le=100)`），传 200 会 422
  const res = await listItemsApi({ page: 1, page_size: 100 })
  items.value = res.data?.items ?? []
}

function openCreate() {
  form.item_id = undefined
  form.produce_num = 1
  form.plan_finish_date = ''
  form.remark = ''
  createVisible.value = true
}

async function submitCreate() {
  if (!form.item_id) {
    ElMessage.warning('请选择物料')
    return
  }
  submitting.value = true
  try {
    await createWorkOrderApi({
      item_id: form.item_id,
      produce_num: form.produce_num,
      plan_finish_date: form.plan_finish_date || undefined,
      remark: form.remark || undefined
    })
    ElMessage.success('工单已创建')
    createVisible.value = false
    await loadList()
  } catch (error) {
    ElMessage.error((error as Error).message || '创建失败')
  } finally {
    submitting.value = false
  }
}

async function start(row: WorkOrderInfo) {
  try {
    await startWorkOrderApi(row.id)
    ElMessage.success('已开始生产')
  } catch (error) {
    ElMessage.error((error as Error).message || '操作失败')
  }
  await loadList()
}

async function complete(row: WorkOrderInfo) {
  const left = num(row.produce_num) - num(row.finish_num)
  const input = await ElMessageBox.prompt(
    `工单 ${row.no}（${row.item_name}）计划 ${num(row.produce_num)}，待入库 ${left}。\n入库后库存立刻增加，且只能入库一次。`,
    '完工入库',
    {
      type: 'warning',
      inputValue: String(left),
      inputPattern: /^\d+(\.\d{1,3})?$/,
      inputErrorMessage: '请填数字（最多三位小数）'
    }
  )
  try {
    const res = await completeWorkOrderApi(row.id, input.value)
    ElMessage.success(`入库完成：${res.data?.qty} 件`)
  } catch (error) {
    // 重复入库会是 409，这里必须把原因显示出来
    ElMessage.error((error as Error).message || '入库失败')
  }
  await loadList()
}

async function cancel(row: WorkOrderInfo) {
  await ElMessageBox.confirm(`取消工单 ${row.no}？取消后不能再入库。`, '取消工单', {
    type: 'warning'
  })
  try {
    await cancelWorkOrderApi(row.id)
    ElMessage.success('已取消')
  } catch (error) {
    ElMessage.error((error as Error).message || '取消失败')
  }
  await loadList()
}

onMounted(async () => {
  // 物料下拉失败不能把整页空白：列表是主内容，下拉只是新建工单时才用
  await Promise.allSettled([loadItems(), loadList()])
})
</script>

<template>
  <div class="work-orders">
    <el-card shadow="never">
      <div class="head">
        <span class="title">生产工单</span>
        <span class="hint">完工入库一次全量入库，重复点会被拦下（库存只加一次）</span>
        <div class="spacer"></div>
        <el-button type="primary" @click="openCreate">新建工单</el-button>
      </div>

      <div class="filters">
        <el-select v-model="status" placeholder="全部状态" clearable style="width: 150px">
          <el-option
            v-for="option in WORK_ORDER_STATUS_OPTIONS"
            :key="option.value"
            :label="option.label"
            :value="option.value"
          />
        </el-select>
        <el-input
          v-model="keyword"
          placeholder="工单号 / 物料名"
          clearable
          style="width: 220px"
          @keyup.enter="
            () => {
              page = 1
              loadList()
            }
          "
        />
        <el-button
          @click="
            () => {
              page = 1
              loadList()
            }
          "
          >查询</el-button
        >
      </div>

      <el-table v-loading="loading" :data="rows" border size="small">
        <el-table-column prop="no" label="工单号" width="180" />
        <el-table-column prop="item_name" label="物料" min-width="150" show-overflow-tooltip />
        <el-table-column label="计划" width="90" align="right">
          <template #default="{ row }">{{ num(row.produce_num) }}</template>
        </el-table-column>
        <el-table-column label="已入库" width="90" align="right">
          <template #default="{ row }">{{ num(row.finish_num) }}</template>
        </el-table-column>
        <el-table-column prop="plan_finish_date" label="计划完工" width="110" />
        <el-table-column label="状态" width="95">
          <template #default="{ row }">
            <el-tag size="small" :type="STATUS_TAG[row.status] || 'info'">
              {{ row.status_label }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="remark" label="备注" min-width="140" show-overflow-tooltip />
        <el-table-column label="操作" width="200" fixed="right">
          <template #default="{ row }">
            <el-button v-if="canStart(row)" link type="primary" @click="start(row)"
              >开始生产</el-button
            >
            <el-button v-if="canComplete(row)" link type="success" @click="complete(row)">
              完工入库
            </el-button>
            <el-button v-if="canComplete(row)" link type="danger" @click="cancel(row)"
              >取消</el-button
            >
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

    <el-dialog v-model="createVisible" title="新建工单" width="480px">
      <el-form label-width="92px">
        <el-form-item label="物料" required>
          <el-select v-model="form.item_id" filterable placeholder="选择物料" style="width: 100%">
            <el-option
              v-for="item in items"
              :key="item.id"
              :label="`${item.code} ${item.name}`"
              :value="item.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="计划数量" required>
          <el-input-number v-model="form.produce_num" :min="0.001" :precision="3" :step="1" />
        </el-form-item>
        <el-form-item label="计划完工">
          <el-date-picker
            v-model="form.plan_finish_date"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="按业务日"
            style="width: 100%"
          />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="form.remark" type="textarea" :rows="2" maxlength="500" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="createVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitCreate">创建</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.work-orders {
  padding: 12px;
}
.head {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-bottom: 12px;
}
.title {
  font-size: 16px;
  font-weight: 600;
}
.hint {
  font-size: 12px;
  color: #909399;
}
.spacer {
  flex: 1;
}
.filters {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
}
.pager {
  justify-content: flex-end;
  margin-top: 12px;
}
</style>
