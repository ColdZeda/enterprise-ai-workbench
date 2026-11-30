<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import {
  ElAlert,
  ElButton,
  ElCard,
  ElDialog,
  ElDrawer,
  ElEmpty,
  ElForm,
  ElFormItem,
  ElInput,
  ElMessage,
  ElOption,
  ElPagination,
  ElSelect,
  ElTable,
  ElTableColumn,
  ElTag,
  ElTimePicker
} from 'element-plus'

import dayjs from 'dayjs'
import {
  createAgentTaskApi,
  listAgentLogsApi,
  listAgentTasksApi,
  listTemplatesApi,
  runAgentTaskApi,
  toggleAgentTaskApi,
  type AgentLogInfo,
  type AgentTaskInfo,
  type AgentTemplate
} from '@/api/agent'

const loading = ref(false)
const tasks = ref<AgentTaskInfo[]>([])
const templates = ref<AgentTemplate[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)

const createVisible = ref(false)
const form = reactive({
  agent_name: '',
  template_key: '',
  trigger_type: 'manual',
  daily_at: '08:00:00',
  biz_prompt: '指出今天最该先处理的三件事，并说明理由。'
})

const logsVisible = ref(false)
const logs = ref<AgentLogInfo[]>([])
const logsLoading = ref(false)
const logsTotal = ref(0)
const logsPage = ref(1)
const logsTaskId = ref<number | null>(null)

const STATUS_TAG: Record<string, 'warning' | 'success' | 'danger'> = {
  running: 'warning',
  success: 'success',
  failed: 'danger'
}

async function loadTasks() {
  loading.value = true
  try {
    const res = await listAgentTasksApi({ page: page.value, page_size: pageSize.value })
    tasks.value = res.data?.items ?? []
    total.value = res.data?.total ?? 0
  } finally {
    loading.value = false
  }
}

function openCreate() {
  form.agent_name = ''
  form.template_key = templates.value[0]?.key ?? 'risk_scan'
  form.trigger_type = 'manual'
  form.daily_at = '08:00:00'
  form.biz_prompt = '指出今天最该先处理的三件事，并说明理由。'
  createVisible.value = true
}

async function submitCreate() {
  if (!form.agent_name.trim()) {
    ElMessage.warning('请填任务名')
    return
  }
  try {
    await createAgentTaskApi({
      agent_name: form.agent_name.trim(),
      template_key: form.template_key,
      trigger_type: form.trigger_type,
      daily_at: form.trigger_type === 'daily' ? form.daily_at : null,
      biz_prompt: form.biz_prompt.trim()
    })
    ElMessage.success('任务已创建')
    createVisible.value = false
    await loadTasks()
  } catch (error) {
    ElMessage.error((error as Error).message || '创建失败')
  }
}

async function run(row: AgentTaskInfo) {
  try {
    const res = await runAgentTaskApi(row.id)
    const log = res.data
    // 降级要说出来：provider=rule 时模型并没有参与，只是规则文案
    if (log?.provider === 'rule') {
      ElMessage.warning(
        `执行完成，但走了规则降级（${log.fallback_reason || 'no_endpoint'}）：文案由规则拼装`
      )
    } else {
      ElMessage.success('执行完成')
    }
    await loadTasks()
    if (logsVisible.value) await loadLogs()
  } catch (error) {
    ElMessage.error((error as Error).message || '执行失败')
  }
}

async function toggle(row: AgentTaskInfo) {
  try {
    await toggleAgentTaskApi(row.id, row.enable ? 0 : 1)
    ElMessage.success(row.enable ? '已停用' : '已启用')
  } catch (error) {
    ElMessage.error((error as Error).message || '操作失败')
  }
  await loadTasks()
}

async function loadLogs() {
  logsLoading.value = true
  try {
    const res = await listAgentLogsApi({
      task_id: logsTaskId.value ?? undefined,
      page: logsPage.value,
      page_size: 10
    })
    logs.value = res.data?.items ?? []
    logsTotal.value = res.data?.total ?? 0
  } finally {
    logsLoading.value = false
  }
}

async function openLogs(row?: AgentTaskInfo) {
  logsTaskId.value = row?.id ?? null
  logsPage.value = 1
  logsVisible.value = true
  await loadLogs()
}

onMounted(async () => {
  const res = await listTemplatesApi()
  templates.value = res.data ?? []
  await loadTasks()
})
</script>

<template>
  <div class="agent">
    <el-card shadow="never">
      <div class="head">
        <span class="title">智能体任务</span>
        <span class="hint">模板按规则查数，模型只负责把结果写成一段人话</span>
        <div class="spacer"></div>
        <el-button size="small" @click="openLogs()">全部日志</el-button>
        <el-button type="primary" size="small" @click="openCreate">新建任务</el-button>
      </div>

      <el-alert
        type="info"
        :closable="false"
        show-icon
        title="没配模型端点也能跑：查询与判定全在规则里，模型不可用时文案由规则拼装，执行日志会标 provider=rule"
        class="tip"
      />

      <el-table v-loading="loading" :data="tasks" border size="small">
        <el-table-column prop="agent_name" label="任务名" min-width="160" show-overflow-tooltip />
        <el-table-column prop="template_name" label="模板" width="140" />
        <el-table-column label="触发" width="130">
          <template #default="{ row }">
            <el-tag v-if="row.trigger_type === 'daily'" size="small" type="primary">
              每天 {{ row.daily_at?.slice(0, 5) }}
            </el-tag>
            <el-tag v-else size="small" type="info">仅手动</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="上次执行" width="150">
          <template #default="{ row }">
            {{ row.last_run_at ? dayjs(row.last_run_at).format('MM-DD HH:mm:ss') : '从未' }}
          </template>
        </el-table-column>
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag size="small" :type="row.enable ? 'success' : 'info'">
              {{ row.enable ? '启用' : '停用' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="230" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="run(row)">立即执行</el-button>
            <el-button link @click="openLogs(row)">日志</el-button>
            <el-button link type="warning" @click="toggle(row)">
              {{ row.enable ? '停用' : '启用' }}
            </el-button>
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
            loadTasks()
          }
        "
      />
    </el-card>

    <el-dialog v-model="createVisible" title="新建智能体任务" width="540px">
      <el-form label-width="96px">
        <el-form-item label="任务名" required>
          <el-input
            v-model="form.agent_name"
            maxlength="128"
            placeholder="例如：每日经营风险巡检"
          />
        </el-form-item>
        <el-form-item label="模板" required>
          <el-select v-model="form.template_key" style="width: 100%">
            <el-option
              v-for="item in templates"
              :key="item.key"
              :label="item.name"
              :value="item.key"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="触发方式">
          <el-select v-model="form.trigger_type" style="width: 100%">
            <el-option label="仅手动" value="manual" />
            <el-option label="每天定时" value="daily" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="form.trigger_type === 'daily'" label="执行时刻">
          <el-time-picker v-model="form.daily_at" value-format="HH:mm:ss" placeholder="每天几点" />
        </el-form-item>
        <el-form-item label="业务指令">
          <el-input v-model="form.biz_prompt" type="textarea" :rows="3" maxlength="2000" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="createVisible = false">取消</el-button>
        <el-button type="primary" @click="submitCreate">创建</el-button>
      </template>
    </el-dialog>

    <el-drawer v-model="logsVisible" title="执行日志" size="620px">
      <el-empty v-if="!logsLoading && logs.length === 0" description="还没有执行记录" />
      <div v-else v-loading="logsLoading" class="logs">
        <div v-for="row in logs" :key="row.id" class="logs__item">
          <div class="logs__head">
            <el-tag size="small" :type="STATUS_TAG[row.status] || 'info'">
              {{ row.status_label }}
            </el-tag>
            <span class="logs__meta">
              #{{ row.id }} · {{ row.trigger_source }} · {{ row.provider || '-' }}
              <template v-if="row.fallback_reason">/{{ row.fallback_reason }}</template>
              · {{ row.cost_ms }}ms
            </span>
            <span class="logs__time">{{ dayjs(row.started_at).format('MM-DD HH:mm:ss') }}</span>
          </div>
          <pre v-if="row.output" class="logs__body">{{ row.output }}</pre>
          <pre v-if="row.error_msg" class="logs__error">{{ row.error_msg }}</pre>
        </div>
      </div>
      <el-pagination
        v-if="logsTotal > 10"
        class="pager"
        layout="total, prev, pager, next"
        :total="logsTotal"
        :page-size="10"
        :current-page="logsPage"
        @current-change="
          (value: number) => {
            logsPage = value
            loadLogs()
          }
        "
      />
    </el-drawer>
  </div>
</template>

<style scoped>
.agent {
  padding: 12px;
}
.head {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-bottom: 10px;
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
.tip {
  margin-bottom: 10px;
}
.pager {
  justify-content: flex-end;
  margin-top: 12px;
}
.logs__item {
  padding: 10px 0;
  border-bottom: 1px dashed var(--el-border-color-lighter);
}
.logs__head {
  display: flex;
  gap: 8px;
  align-items: center;
}
.logs__meta {
  font-size: 12px;
  color: #909399;
}
.logs__time {
  margin-left: auto;
  font-size: 12px;
  color: #c0c4cc;
}
.logs__body {
  padding: 8px;
  margin: 8px 0 0;
  font-family: var(--el-font-family-mono, monospace);
  font-size: 12px;
  line-height: 1.6;
  white-space: pre-wrap;
  background: var(--el-fill-color-light);
  border-radius: 4px;
}
.logs__error {
  padding: 8px;
  margin: 8px 0 0;
  font-size: 12px;
  color: var(--el-color-danger);
  white-space: pre-wrap;
  background: var(--el-color-danger-light-9);
  border-radius: 4px;
}
</style>
