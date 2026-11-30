<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import {
  ElAlert,
  ElButton,
  ElDialog,
  ElDivider,
  ElDrawer,
  ElForm,
  ElFormItem,
  ElInput,
  ElMessage,
  ElOption,
  ElPagination,
  ElSelect,
  ElSwitch,
  ElTable,
  ElTableColumn,
  ElTag
} from 'element-plus'

import {
  listAgentConfigsApi,
  listAgentToolsApi,
  runAgentConfigApi,
  saveAgentConfigApi,
  toggleAgentConfigApi,
  type AgentConfigInfo,
  type AgentRecordInfo,
  type AgentToolInfo
} from '@/api/agent'

const props = defineProps<{ mode: 'simple' | 'advanced' }>()

const isAdvanced = computed(() => props.mode === 'advanced')
const title = computed(() => (isAdvanced.value ? '高级智能体' : '简易智能体'))
const hint = computed(() =>
  isAdvanced.value
    ? '固定链：按顺序跑写死的步骤，没有分支、没有环——失败就停。这就是「不做 DAG」的落地'
    : '勾几个只读工具，按顺序各跑一次，模型只负责把结果写成一段人话'
)

const loading = ref(false)
const rows = ref<AgentConfigInfo[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const tools = ref<AgentToolInfo[]>([])

/* ---- 编辑 ---- */
const editing = ref(false)
const saving = ref(false)
const form = reactive({
  id: null as number | null,
  code: '',
  name: '',
  instruction: '',
  tools: [] as string[],
  chain: [] as { tool: string; argsText: string }[],
  enable: 1,
  remark: ''
})

/* ---- 试跑 ---- */
const running = ref(false)
const runOpen = ref(false)
const runInput = ref('')
const runTarget = ref<AgentConfigInfo | null>(null)
const record = ref<AgentRecordInfo | null>(null)

async function load() {
  loading.value = true
  try {
    const res = await listAgentConfigsApi({
      mode: props.mode,
      page: page.value,
      page_size: pageSize.value
    })
    rows.value = res.data.items || []
    total.value = res.data.total || 0
  } finally {
    loading.value = false
  }
}

async function loadTools() {
  const res = await listAgentToolsApi()
  tools.value = res.data || []
}

function openCreate() {
  form.id = null
  form.code = ''
  form.name = ''
  form.instruction = ''
  form.tools = []
  form.chain = []
  form.enable = 1
  form.remark = ''
  editing.value = true
}

function openEdit(row: AgentConfigInfo) {
  form.id = row.id
  form.code = row.code
  form.name = row.name
  form.instruction = row.instruction
  form.tools = [...row.tools]
  form.chain = row.chain.map((step) => ({
    tool: step.tool,
    argsText: JSON.stringify(step.args || {}, null, 0)
  }))
  form.enable = row.enable
  form.remark = row.remark || ''
  editing.value = true
}

function addStep() {
  form.chain.push({ tool: tools.value[0]?.name || '', argsText: '{}' })
}

function removeStep(index: number) {
  form.chain.splice(index, 1)
}

async function save() {
  if (!form.code.trim() || !form.name.trim() || !form.instruction.trim()) {
    ElMessage.warning('编码、名称、指令都要填')
    return
  }
  let chain: { tool: string; args: Record<string, unknown> }[] = []
  if (isAdvanced.value) {
    try {
      chain = form.chain.map((step) => ({
        tool: step.tool,
        args: step.argsText.trim() ? JSON.parse(step.argsText) : {}
      }))
    } catch {
      // 参数是给人手写的 JSON，写错了当场告诉他，不要在后端抛 500
      ElMessage.error('步骤参数必须是合法 JSON，例如 {"below_safety": true}')
      return
    }
  }
  saving.value = true
  try {
    await saveAgentConfigApi({
      id: form.id ?? undefined,
      code: form.code.trim(),
      name: form.name.trim(),
      mode: props.mode,
      instruction: form.instruction.trim(),
      tools: isAdvanced.value ? [] : form.tools,
      chain,
      enable: form.enable,
      remark: form.remark.trim() || null
    })
    ElMessage.success('已保存')
    editing.value = false
    await load()
  } finally {
    saving.value = false
  }
}

async function toggle(row: AgentConfigInfo) {
  const next = row.enable ? 0 : 1
  await toggleAgentConfigApi(row.id, next)
  ElMessage.success(next ? '已启用' : '已停用')
  await load()
}

function openRun(row: AgentConfigInfo) {
  runTarget.value = row
  runInput.value = ''
  record.value = null
  runOpen.value = true
}

async function run() {
  if (!runTarget.value) return
  if (!runInput.value.trim()) {
    ElMessage.warning('先写一句输入')
    return
  }
  running.value = true
  try {
    const res = await runAgentConfigApi(runTarget.value.id, runInput.value.trim())
    record.value = res.data
    ElMessage.success(
      res.data.status === 'success' ? `跑完 ${res.data.steps.length} 步` : '执行中断，看下面的步骤'
    )
  } finally {
    running.value = false
  }
}

function toolLabel(name: string) {
  return tools.value.find((item) => item.name === name)?.description || name
}

onMounted(async () => {
  await Promise.allSettled([loadTools(), load()])
})
</script>

<template>
  <el-card shadow="never">
    <div class="head">
      <span class="title">{{ title }}</span>
      <span class="hint">{{ hint }}</span>
      <div class="spacer"></div>
      <el-button size="small" :loading="loading" @click="load">刷新</el-button>
      <el-button type="primary" size="small" @click="openCreate">新建</el-button>
    </div>

    <el-alert
      v-if="isAdvanced"
      type="info"
      :closable="false"
      show-icon
      class="tip"
      title="高级只做固定链：有序步骤 + 写死的参数。没有分支、没有条件、没有环——所以它不是 DAG，也不需要节点表。"
    />

    <el-table v-loading="loading" :data="rows" border size="small">
      <el-table-column label="名称 / 编码" min-width="200">
        <template #default="{ row }">
          <div class="cfg-name">{{ row.name }}</div>
          <div class="cfg-key">{{ row.code }}</div>
        </template>
      </el-table-column>
      <el-table-column label="步骤" width="70">
        <template #default="{ row }">{{ row.step_count }}</template>
      </el-table-column>
      <el-table-column label="状态" width="80">
        <template #default="{ row }">
          <el-tag size="small" :type="row.enable ? 'success' : 'info'">
            {{ row.enable ? '启用' : '停用' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="remark" label="说明" min-width="220" show-overflow-tooltip />
      <el-table-column label="操作" width="190">
        <template #default="{ row }">
          <el-button size="small" type="primary" plain @click="openRun(row)">试跑</el-button>
          <el-button size="small" @click="openEdit(row)">编辑</el-button>
          <el-button size="small" text @click="toggle(row)">
            {{ row.enable ? '停用' : '启用' }}
          </el-button>
        </template>
      </el-table-column>
    </el-table>

    <div class="foot">
      <el-pagination
        v-model:current-page="page"
        v-model:page-size="pageSize"
        :total="total"
        :page-sizes="[20, 50, 100]"
        layout="total, sizes, prev, pager, next"
        size="small"
        @current-change="load"
        @size-change="load"
      />
    </div>

    <!-- 编辑 -->
    <el-dialog v-model="editing" :title="form.id ? `编辑：${form.name}` : `新建${title}`" width="720px">
      <el-form label-width="90px" size="small">
        <el-form-item label="编码">
          <el-input v-model="form.code" placeholder="如 stock-report（唯一）" maxlength="32" />
        </el-form-item>
        <el-form-item label="名称">
          <el-input v-model="form.name" maxlength="64" />
        </el-form-item>
        <el-form-item label="指令">
          <el-input
            v-model="form.instruction"
            type="textarea"
            :rows="3"
            placeholder="给模型的一段话：它该说什么、不该说什么"
          />
        </el-form-item>

        <el-form-item v-if="!isAdvanced" label="可调工具">
          <el-select v-model="form.tools" multiple style="width: 100%" placeholder="勾只读工具">
            <el-option
              v-for="tool in tools"
              :key="tool.name"
              :label="`${tool.name} — ${tool.description}`"
              :value="tool.name"
            />
          </el-select>
          <div class="hint small">只能勾只读工具；草稿工具要走人工确认协议，不在这条链路上</div>
        </el-form-item>

        <template v-else>
          <el-divider content-position="left">固定链（按顺序执行）</el-divider>
          <div v-for="(step, index) in form.chain" :key="index" class="step-row">
            <span class="step-seq">{{ index + 1 }}</span>
            <el-select v-model="step.tool" size="small" style="width: 220px">
              <el-option
                v-for="tool in tools"
                :key="tool.name"
                :label="tool.name"
                :value="tool.name"
              />
            </el-select>
            <el-input v-model="step.argsText" size="small" placeholder='参数 JSON，如 {"below_safety": true}' />
            <el-button size="small" text type="danger" @click="removeStep(index)">删</el-button>
            <div class="step-desc">{{ toolLabel(step.tool) }}</div>
          </div>
          <el-button size="small" @click="addStep">加一步</el-button>
        </template>

        <el-form-item label="停用" class="mt">
          <el-switch :model-value="form.enable === 0" @change="form.enable = form.enable ? 0 : 1" />
        </el-form-item>
        <el-form-item label="说明">
          <el-input v-model="form.remark" maxlength="255" placeholder="可选：给同事看的备注" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button size="small" @click="editing = false">取消</el-button>
        <el-button size="small" type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>

    <!-- 试跑 -->
    <el-drawer v-model="runOpen" :title="`试跑：${runTarget?.name || ''}`" size="640px">
      <el-input
        v-model="runInput"
        type="textarea"
        :rows="2"
        placeholder="一句话输入，如「这周该补什么」"
      />
      <el-button class="run-btn" type="primary" size="small" :loading="running" @click="run">
        运行
      </el-button>

      <template v-if="record">
        <el-divider content-position="left">执行结果</el-divider>
        <div class="run-meta">
          <el-tag size="small" :type="record.status === 'success' ? 'success' : 'danger'">
            {{ record.status }}
          </el-tag>
          <span class="hint">
            {{ record.steps.length }} 步 · {{ record.cost_ms }} ms · provider={{ record.provider }}
            <template v-if="record.fallback_reason">（降级：{{ record.fallback_reason }}）</template>
          </span>
        </div>

        <el-table :data="record.steps" border size="small" class="mt">
          <el-table-column prop="seq" label="#" width="44" />
          <el-table-column prop="tool" label="工具" width="170" />
          <el-table-column label="结果" min-width="200">
            <template #default="{ row }">
              <span v-if="row.ok">{{ row.summary }}</span>
              <span v-else class="err">{{ row.error }}</span>
            </template>
          </el-table-column>
          <el-table-column label="耗时" width="80">
            <template #default="{ row }">{{ row.cost_ms }} ms</template>
          </el-table-column>
        </el-table>

        <el-divider content-position="left">输出</el-divider>
        <pre class="output">{{ record.output }}</pre>
      </template>
    </el-drawer>
  </el-card>
</template>

<style scoped>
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
.hint.small {
  margin-left: 8px;
}
.spacer {
  flex: 1;
}
.tip {
  margin-bottom: 10px;
}
.cfg-name {
  font-size: 13px;
}
.cfg-key {
  font-size: 12px;
  color: #909399;
}
.foot {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
}
.step-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin-bottom: 6px;
}
.step-seq {
  width: 18px;
  color: #909399;
  font-size: 12px;
}
.step-desc {
  width: 100%;
  padding-left: 26px;
  font-size: 12px;
  color: #909399;
}
.mt {
  margin-top: 12px;
}
.run-btn {
  margin-top: 8px;
}
.run-meta {
  display: flex;
  gap: 10px;
  align-items: center;
}
.err {
  color: #f56c6c;
}
.output {
  padding: 10px;
  font-size: 12px;
  white-space: pre-wrap;
  background: var(--el-fill-color-light);
  border-radius: 4px;
}
</style>
