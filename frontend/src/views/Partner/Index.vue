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
  ElTabPane,
  ElTabs,
  ElTag
} from 'element-plus'

import { useUserStore } from '@/store/modules/user'
import { listOrgUsersApi } from '@/api/org'
import {
  SETTLE_STATUS_OPTIONS,
  SETTLE_TYPE_OPTIONS,
  PARTNER_TYPE_OPTIONS,
  cancelFlowApi,
  createPerformanceApi,
  listConfigsApi,
  listPerformancesApi,
  listRulesApi,
  listSettlesApi,
  saveConfigApi,
  saveRuleApi,
  settleFlowApi,
  type PartnerConfigInfo,
  type PartnerPerformanceInfo,
  type PartnerRuleInfo,
  type PerformanceSummary,
  type SettleFlowInfo,
  type SettleSummary
} from '@/api/partner'

const userStore = useUserStore()
const activeTab = ref('config')

const users = ref<{ id: number; real_name: string }[]>([])
const canPickUser = ref(false)

function money(value: number | string | null | undefined) {
  if (value === null || value === undefined) return '0.00'
  return Number(value).toFixed(2)
}

/** /org/users 要 system:user；没有这个码就不发请求，退化成"只能给自己登记" */
async function loadUsers() {
  if (!userStore.hasMenu('system:user')) {
    users.value = []
    canPickUser.value = false
    return
  }
  try {
    // 后端 page_size 上限是 100（`Query(le=100)`），传 200 会 422
    const res = await listOrgUsersApi({ page: 1, page_size: 100 })
    users.value = (res.data?.items ?? []).map((row) => ({ id: row.id, real_name: row.real_name }))
    canPickUser.value = true
  } catch {
    users.value = []
    canPickUser.value = false
  }
}

function selfUserId(): number {
  return Number(userStore.getUserInfo?.id ?? 0)
}

// ---------------- 分权 ----------------

const configs = ref<PartnerConfigInfo[]>([])
const configLoading = ref(false)
const configVisible = ref(false)
const configForm = reactive({
  user_id: undefined as number | undefined,
  partner_type: 'business',
  data_scope: 1,
  menu_codes: '',
  default_ratio: 5,
  enable: 1,
  remark: ''
})

async function loadConfigs() {
  configLoading.value = true
  try {
    const res = await listConfigsApi()
    configs.value = res.data ?? []
  } finally {
    configLoading.value = false
  }
}

function openConfig(row?: PartnerConfigInfo) {
  configForm.user_id = row?.user_id
  configForm.partner_type = row?.partner_type ?? 'business'
  configForm.data_scope = row?.data_scope ?? 1
  configForm.menu_codes = (row?.menu_codes ?? []).join(',')
  configForm.default_ratio = Number(row?.default_ratio ?? 5)
  configForm.enable = row?.enable ?? 1
  configForm.remark = row?.remark ?? ''
  configVisible.value = true
}

async function submitConfig() {
  if (!configForm.user_id) {
    ElMessage.warning('请选择员工')
    return
  }
  try {
    await saveConfigApi({
      user_id: configForm.user_id,
      partner_type: configForm.partner_type,
      data_scope: configForm.data_scope,
      menu_codes: configForm.menu_codes
        .split(',')
        .map((code) => code.trim())
        .filter(Boolean),
      default_ratio: configForm.default_ratio,
      enable: configForm.enable,
      remark: configForm.remark || undefined
    })
    ElMessage.success('已保存。菜单与数据范围下一次请求即生效')
    configVisible.value = false
    await loadConfigs()
  } catch (error) {
    ElMessage.error((error as Error).message || '保存失败')
  }
}

// ---------------- 分利规则 ----------------

const rules = ref<PartnerRuleInfo[]>([])
const ruleVisible = ref(false)
const ruleForm = reactive({
  user_id: undefined as number | undefined,
  settle_type: 'order',
  ratio: 5,
  min_amount: undefined as number | undefined,
  enable: 1
})

async function loadRules() {
  const res = await listRulesApi()
  rules.value = res.data ?? []
}

function openRule(row?: PartnerRuleInfo) {
  ruleForm.user_id = row?.user_id
  ruleForm.settle_type = row?.settle_type ?? 'order'
  ruleForm.ratio = Number(row?.ratio ?? 5)
  ruleForm.min_amount = row?.min_amount ? Number(row.min_amount) : undefined
  ruleForm.enable = row?.enable ?? 1
  ruleVisible.value = true
}

async function submitRule() {
  if (!ruleForm.user_id) {
    ElMessage.warning('请选择合伙人')
    return
  }
  try {
    await saveRuleApi({
      user_id: ruleForm.user_id,
      settle_type: ruleForm.settle_type,
      ratio: ruleForm.ratio,
      min_amount: ruleForm.min_amount ?? null,
      enable: ruleForm.enable
    })
    ElMessage.success('规则已保存')
    ruleVisible.value = false
    await loadRules()
  } catch (error) {
    ElMessage.error((error as Error).message || '保存失败')
  }
}

// ---------------- 业绩台账 ----------------

const performances = ref<PartnerPerformanceInfo[]>([])
const perfSummary = ref<PerformanceSummary | null>(null)
const perfPage = ref(1)
const perfTotal = ref(0)
const perfLoading = ref(false)
const perfVisible = ref(false)
const perfForm = reactive({
  user_id: undefined as number | undefined,
  performance_amount: 1000,
  remark: ''
})

async function loadPerformances() {
  perfLoading.value = true
  try {
    const res = await listPerformancesApi({ page: perfPage.value, page_size: 10 })
    performances.value = res.data?.items ?? []
    perfTotal.value = res.data?.total ?? 0
    perfSummary.value = res.data?.summary ?? null
  } finally {
    perfLoading.value = false
  }
}

function openPerformance() {
  perfForm.user_id = selfUserId()
  perfForm.performance_amount = 1000
  perfForm.remark = ''
  perfVisible.value = true
}

async function submitPerformance() {
  if (!perfForm.user_id) {
    ElMessage.warning('请选择合伙人')
    return
  }
  try {
    const res = await createPerformanceApi({
      user_id: perfForm.user_id,
      performance_amount: perfForm.performance_amount,
      remark: perfForm.remark || undefined
    })
    // 没算出结算时要说清为什么，不能静默成功
    const reason = res.data?.settle_skip_reason
    if (reason) {
      ElMessage.warning(`已登记，但未生成结算：${reason}`)
    } else {
      ElMessage.success('已登记，并生成一条待结算流水')
    }
    perfVisible.value = false
    await loadPerformances()
  } catch (error) {
    ElMessage.error((error as Error).message || '登记失败')
  }
}

// ---------------- 结算流水 ----------------

const settles = ref<SettleFlowInfo[]>([])
const settleSummary = ref<SettleSummary | null>(null)
const settlePage = ref(1)
const settleTotal = ref(0)
const settleLoading = ref(false)
const settleStatus = ref('')

const STATUS_TAG: Record<string, 'warning' | 'success' | 'info'> = {
  pending: 'warning',
  settled: 'success',
  cancelled: 'info'
}

async function loadSettles() {
  settleLoading.value = true
  try {
    const res = await listSettlesApi({
      status: settleStatus.value || undefined,
      page: settlePage.value,
      page_size: 10
    })
    settles.value = res.data?.items ?? []
    settleTotal.value = res.data?.total ?? 0
    settleSummary.value = res.data?.summary ?? null
  } finally {
    settleLoading.value = false
  }
}

async function markSettled(row: SettleFlowInfo) {
  await ElMessageBox.confirm(
    `确认结算 #${row.id}（${money(row.settle_amount)}）？确认后不能作废。`,
    '确认结算',
    { type: 'warning' }
  )
  try {
    await settleFlowApi(row.id)
    ElMessage.success('已标记为已结算')
  } catch (error) {
    ElMessage.error((error as Error).message || '操作失败')
  }
  await loadSettles()
}

async function cancelSettle(row: SettleFlowInfo) {
  await ElMessageBox.confirm(`作废结算流水 #${row.id}？`, '作废', { type: 'warning' })
  try {
    await cancelFlowApi(row.id)
    ElMessage.success('已作废')
  } catch (error) {
    ElMessage.error((error as Error).message || '操作失败')
  }
  await loadSettles()
}

const canConfig = () => userStore.hasMenu('partner:config')
const canRule = () => userStore.hasMenu('partner:rule')
const canPerformance = () => userStore.hasMenu('partner:performance')
const canSettle = () => userStore.hasMenu('partner:settle')

async function loadActive() {
  if (activeTab.value === 'config' && canConfig()) await loadConfigs()
  if (activeTab.value === 'rule' && canRule()) await loadRules()
  if (activeTab.value === 'performance' && canPerformance()) await loadPerformances()
  if (activeTab.value === 'settle' && canSettle()) await loadSettles()
}

onMounted(async () => {
  await loadUsers()
  // 默认落在第一个有权限的 tab 上
  if (!canConfig()) {
    if (canRule()) activeTab.value = 'rule'
    else if (canPerformance()) activeTab.value = 'performance'
    else if (canSettle()) activeTab.value = 'settle'
  }
  await loadActive()
})
</script>

<template>
  <div class="partner">
    <el-card shadow="never">
      <div class="head">
        <span class="title">合伙人</span>
        <span class="hint">分权 · 分利 · 业绩 · 结算 —— 风险不在这一页，在待办中心</span>
      </div>

      <el-tabs v-model="activeTab" @tab-change="loadActive">
        <el-tab-pane v-if="canConfig()" label="分权" name="config">
          <div class="toolbar">
            <span class="note"> 配了菜单码与数据范围会立刻并进这个人的权限（只放大、不缩小） </span>
            <el-button type="primary" size="small" :disabled="!canPickUser" @click="openConfig()">
              新增 / 编辑
            </el-button>
          </div>
          <el-table v-loading="configLoading" :data="configs" border size="small">
            <el-table-column prop="real_name" label="员工" width="120" />
            <el-table-column prop="partner_type_label" label="类型" width="120" />
            <el-table-column prop="data_scope_label" label="数据范围" width="100" />
            <el-table-column prop="default_ratio" label="默认比例(%)" width="120" align="right" />
            <el-table-column label="额外菜单码" min-width="220">
              <template #default="{ row }">
                <el-tag v-for="code in row.menu_codes" :key="code" size="small" class="code-tag">
                  {{ code }}
                </el-tag>
                <span v-if="row.menu_codes.length === 0" class="empty">（无）</span>
              </template>
            </el-table-column>
            <el-table-column label="状态" width="90">
              <template #default="{ row }">
                <el-tag size="small" :type="row.enable ? 'success' : 'info'">
                  {{ row.enable ? '启用' : '停用' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="90">
              <template #default="{ row }">
                <el-button link type="primary" @click="openConfig(row)">编辑</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <el-tab-pane v-if="canRule()" label="分利" name="rule">
          <div class="toolbar">
            <span class="note">分成 = 基数 × 比例；基数是订单金额或业绩金额，不做毛利估算</span>
            <el-button type="primary" size="small" :disabled="!canPickUser" @click="openRule()">
              新增 / 编辑
            </el-button>
          </div>
          <el-table :data="rules" border size="small">
            <el-table-column prop="real_name" label="合伙人" width="120" />
            <el-table-column prop="settle_type_label" label="结算模式" width="120" />
            <el-table-column prop="ratio" label="比例(%)" width="100" align="right" />
            <el-table-column label="起算门槛" width="120" align="right">
              <template #default="{ row }">{{
                row.min_amount ? money(row.min_amount) : '—'
              }}</template>
            </el-table-column>
            <el-table-column label="状态" width="90">
              <template #default="{ row }">
                <el-tag size="small" :type="row.enable ? 'success' : 'info'">
                  {{ row.enable ? '启用' : '停用' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="90">
              <template #default="{ row }">
                <el-button link type="primary" @click="openRule(row)">编辑</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <el-tab-pane v-if="canPerformance()" label="业绩" name="performance">
          <div class="summary">
            <div class="summary__item">
              <span class="summary__num">{{ money(perfSummary?.performance_amount) }}</span>
              <span class="summary__label">累计业绩</span>
            </div>
            <div class="summary__item">
              <span class="summary__num">{{ money(perfSummary?.estimate_amount) }}</span>
              <span class="summary__label">预估分成</span>
            </div>
            <div class="spacer"></div>
            <el-button type="primary" size="small" @click="openPerformance">登记业绩</el-button>
          </div>
          <el-table v-loading="perfLoading" :data="performances" border size="small">
            <el-table-column prop="real_name" label="合伙人" width="110" />
            <el-table-column prop="period" label="期间" width="100" />
            <el-table-column label="业绩金额" width="120" align="right">
              <template #default="{ row }">{{ money(row.performance_amount) }}</template>
            </el-table-column>
            <el-table-column prop="ratio" label="比例(%)" width="100" align="right" />
            <el-table-column label="预估分成" width="120" align="right">
              <template #default="{ row }">{{ money(row.estimate_amount) }}</template>
            </el-table-column>
            <el-table-column prop="remark" label="备注" min-width="160" show-overflow-tooltip />
          </el-table>
          <el-pagination
            class="pager"
            layout="total, prev, pager, next"
            :total="perfTotal"
            :page-size="10"
            :current-page="perfPage"
            @current-change="
              (value: number) => {
                perfPage = value
                loadPerformances()
              }
            "
          />
        </el-tab-pane>

        <el-tab-pane v-if="canSettle()" label="结算" name="settle">
          <div class="summary">
            <div class="summary__item">
              <span class="summary__num">{{ settleSummary?.count ?? 0 }}</span>
              <span class="summary__label">流水笔数</span>
            </div>
            <div class="summary__item">
              <span class="summary__num">{{ money(settleSummary?.pending_amount) }}</span>
              <span class="summary__label">待结算</span>
            </div>
            <div class="summary__item">
              <span class="summary__num">{{ money(settleSummary?.settled_amount) }}</span>
              <span class="summary__label">已结算</span>
            </div>
            <div class="spacer"></div>
            <el-select
              v-model="settleStatus"
              placeholder="全部状态"
              clearable
              size="small"
              style="width: 130px"
              @change="
                () => {
                  settlePage = 1
                  loadSettles()
                }
              "
            >
              <el-option
                v-for="option in SETTLE_STATUS_OPTIONS"
                :key="option.value"
                :label="option.label"
                :value="option.value"
              />
            </el-select>
          </div>
          <el-table v-loading="settleLoading" :data="settles" border size="small">
            <el-table-column prop="real_name" label="合伙人" width="100" />
            <el-table-column prop="settle_type_label" label="模式" width="100" />
            <el-table-column label="基数" width="110" align="right">
              <template #default="{ row }">{{ money(row.base_amount) }}</template>
            </el-table-column>
            <el-table-column prop="ratio" label="比例(%)" width="100" align="right" />
            <el-table-column label="分成金额" width="120" align="right">
              <template #default="{ row }">{{ money(row.settle_amount) }}</template>
            </el-table-column>
            <el-table-column label="状态" width="95">
              <template #default="{ row }">
                <el-tag size="small" :type="STATUS_TAG[row.status] || 'info'">
                  {{ row.status_label }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="remark" label="来源" min-width="180" show-overflow-tooltip />
            <el-table-column label="操作" width="150" fixed="right">
              <template #default="{ row }">
                <el-button
                  v-if="row.status === 'pending'"
                  link
                  type="success"
                  @click="markSettled(row)"
                >
                  确认结算
                </el-button>
                <el-button
                  v-if="row.status === 'pending'"
                  link
                  type="danger"
                  @click="cancelSettle(row)"
                >
                  作废
                </el-button>
              </template>
            </el-table-column>
          </el-table>
          <el-pagination
            class="pager"
            layout="total, prev, pager, next"
            :total="settleTotal"
            :page-size="10"
            :current-page="settlePage"
            @current-change="
              (value: number) => {
                settlePage = value
                loadSettles()
              }
            "
          />
        </el-tab-pane>
      </el-tabs>
    </el-card>

    <el-dialog v-model="configVisible" title="合伙人分权配置" width="520px">
      <el-form label-width="110px">
        <el-form-item label="员工" required>
          <el-select v-model="configForm.user_id" filterable style="width: 100%">
            <el-option
              v-for="user in users"
              :key="user.id"
              :label="user.real_name"
              :value="user.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="合伙人类型">
          <el-select v-model="configForm.partner_type" style="width: 100%">
            <el-option
              v-for="option in PARTNER_TYPE_OPTIONS"
              :key="option.value"
              :label="option.label"
              :value="option.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="数据范围">
          <el-select v-model="configForm.data_scope" style="width: 100%">
            <el-option label="本人" :value="1" />
            <el-option label="本部门" :value="2" />
            <el-option label="全企业" :value="3" />
          </el-select>
        </el-form-item>
        <el-form-item label="额外菜单码">
          <el-input
            v-model="configForm.menu_codes"
            placeholder="逗号分隔，例如 inv:stock,fin:payable"
          />
        </el-form-item>
        <el-form-item label="默认比例(%)">
          <el-input-number v-model="configForm.default_ratio" :min="0" :max="100" :precision="2" />
        </el-form-item>
        <el-form-item label="启用">
          <el-select v-model="configForm.enable" style="width: 100%">
            <el-option label="启用" :value="1" />
            <el-option label="停用" :value="0" />
          </el-select>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="configForm.remark" type="textarea" :rows="2" maxlength="500" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="configVisible = false">取消</el-button>
        <el-button type="primary" @click="submitConfig">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="ruleVisible" title="分利规则" width="480px">
      <el-form label-width="110px">
        <el-form-item label="合伙人" required>
          <el-select v-model="ruleForm.user_id" filterable style="width: 100%">
            <el-option
              v-for="user in users"
              :key="user.id"
              :label="user.real_name"
              :value="user.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="结算模式">
          <el-select v-model="ruleForm.settle_type" style="width: 100%">
            <el-option
              v-for="option in SETTLE_TYPE_OPTIONS"
              :key="option.value"
              :label="option.label"
              :value="option.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="分成比例(%)">
          <el-input-number
            v-model="ruleForm.ratio"
            :min="0"
            :max="100"
            :precision="2"
            :step="0.5"
          />
        </el-form-item>
        <el-form-item label="起算门槛">
          <el-input-number v-model="ruleForm.min_amount" :min="0" :precision="2" />
          <span class="tip">留空 = 没有门槛</span>
        </el-form-item>
        <el-form-item label="启用">
          <el-select v-model="ruleForm.enable" style="width: 100%">
            <el-option label="启用" :value="1" />
            <el-option label="停用" :value="0" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="ruleVisible = false">取消</el-button>
        <el-button type="primary" @click="submitRule">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="perfVisible" title="登记业绩" width="460px">
      <el-form label-width="100px">
        <el-form-item label="合伙人" required>
          <el-select
            v-model="perfForm.user_id"
            filterable
            :disabled="!canPickUser"
            style="width: 100%"
          >
            <el-option
              v-for="user in users.length ? users : [{ id: selfUserId(), real_name: '我自己' }]"
              :key="user.id"
              :label="user.real_name"
              :value="user.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="业绩金额" required>
          <el-input-number v-model="perfForm.performance_amount" :min="0.01" :precision="2" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="perfForm.remark" type="textarea" :rows="2" maxlength="500" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="perfVisible = false">取消</el-button>
        <el-button type="primary" @click="submitPerformance">登记</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.partner {
  padding: 12px;
}
.head {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-bottom: 6px;
}
.title {
  font-size: 16px;
  font-weight: 600;
}
.hint {
  font-size: 12px;
  color: #909399;
}
.toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 10px;
}
.note {
  flex: 1;
  font-size: 12px;
  color: #909399;
}
.summary {
  display: flex;
  align-items: center;
  gap: 24px;
  padding: 10px 0;
  margin-bottom: 10px;
  border-bottom: 1px dashed var(--el-border-color-lighter);
}
.summary__item {
  display: flex;
  flex-direction: column;
}
.summary__num {
  font-size: 20px;
  font-weight: 600;
}
.summary__label {
  font-size: 12px;
  color: #909399;
}
.spacer {
  flex: 1;
}
.pager {
  justify-content: flex-end;
  margin-top: 12px;
}
.code-tag {
  margin-right: 4px;
}
.empty {
  font-size: 12px;
  color: #c0c4cc;
}
.tip {
  margin-left: 8px;
  font-size: 12px;
  color: #909399;
}
</style>
