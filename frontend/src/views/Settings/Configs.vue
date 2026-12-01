<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import {
  ElAlert,
  ElButton,
  ElDescriptions,
  ElDescriptionsItem,
  ElForm,
  ElFormItem,
  ElInput,
  ElMessage,
  ElOption,
  ElSelect,
  ElSwitch,
  ElTable,
  ElTableColumn,
  ElTag
} from 'element-plus'

import {
  getAiSecretsApi,
  getRuntimeApi,
  listConfigsApi,
  probeAiApi,
  saveAiSecretsApi,
  updateConfigsApi,
  updateKbProvidersApi,
  type AiGroupDraft,
  type AiGroupInfo,
  type ConfigInfo,
  type ProviderChoice,
  type ProviderSlot,
  type RuntimeInfo
} from '@/api/settings'

const loading = ref(false)
const saving = ref(false)
const switching = ref(false)
const configs = ref<ConfigInfo[]>([])
const runtime = ref<RuntimeInfo | null>(null)
/** 只提交改过的键：没动的不发，免得把别人刚改的值盖回去 */
const draft = reactive<Record<string, string>>({})

/**
 * 这三条有专门的「检索档位」卡片（带能力检测与原因），
 * 通用列表里再出现一次就是同一个值两个入口，必然改到对不上。
 */
const PROVIDER_KEYS = ['kb.embed_provider', 'kb.rerank_provider', 'kb.provider_fallback']
const visibleConfigs = computed(() =>
  configs.value.filter((row) => !PROVIDER_KEYS.includes(row.config_key))
)

/**
 * 下拉里用 `env` 表示"跟随 .env"，而不是空字符串：Element Plus 把 `''` 当没选，
 * 会把"跟随 .env"显示成灰色的「请选择」，用户看不出当前是哪种。
 */
type TierValue = 'env' | 'local' | 'remote' | 'off'

const providerDraft = reactive<{
  embed_provider: TierValue
  rerank_provider: TierValue
  fallback: boolean
}>({ embed_provider: 'env', rerank_provider: 'env', fallback: true })

const SOURCE_LABELS: Record<string, string> = {
  page: '页面设置',
  env: '环境变量',
  fallback: '自动降级'
}
const KIND_LABELS: Record<string, string> = {
  local: '本地模型',
  remote: '云端接口',
  off: '关闭'
}

/* ---------------- 模型接入（三组密钥） ---------------- */
const aiGroups = ref<AiGroupInfo[]>([])
const aiEmbedDim = ref(0)
const aiSaving = ref(false)
const aiProbing = ref<Record<string, boolean>>({})
const aiResult = ref<Record<string, { ok: boolean; message: string }>>({})
const aiDraft = reactive<Record<'llm' | 'embed' | 'rerank', AiGroupDraft>>({
  llm: { base_url: '', api_key: '', model: '' },
  embed: { base_url: '', api_key: '', model: '' },
  rerank: { base_url: '', api_key: '', model: '' }
})

function syncAiDraft(groups: AiGroupInfo[]) {
  aiGroups.value = groups
  for (const group of groups) {
    const key = group.kind
    // 密钥**永远不回填**：接口只给掩码，留空就是"不改"
    aiDraft[key] = { base_url: group.base_url ?? '', api_key: '', model: group.model ?? '' }
  }
}

const AI_SOURCE_LABELS: Record<string, string> = {
  page: '页面',
  env: '.env',
  'page+env': '页面+.env',
  none: '未配置'
}

function aiSourceLabel(group: AiGroupInfo) {
  return AI_SOURCE_LABELS[group.source] ?? group.source
}

/** 输入框空着时，直接说明"这一格会落到 .env 的哪个值上" */
function aiEndpointPlaceholder(group: AiGroupInfo) {
  if (group.env_base_url) return `跟随 .env：${group.env_base_url}`
  return 'https://…/v1（精排填完整端点）'
}

function aiModelPlaceholder(group: AiGroupInfo) {
  if (group.env_model) return `跟随 .env：${group.env_model}`
  return '模型名'
}

function aiPlaceholder(group: AiGroupInfo) {
  if (group.undecryptable) return '解不开，请重新填写'
  if (group.api_key_set) return `${group.api_key_masked ?? '已配置'}（留空不改）`
  // 百炼一串 key 同时管向量与精排：精排留空就沿用向量那组的（D-036）
  if (group.key_from === 'embed_page') return '留空 = 沿用页面向量那组的 key'
  if (group.key_from === 'embed_env') return '留空 = 沿用 .env 向量那组的 key'
  // `.env` 里已经配好了：空框不代表"没配"，别让人以为要重填（D-039）
  if (group.key_from === 'env') return '已配置（.env），留空不改'
  return '未配置，粘贴 key'
}

async function saveAi() {
  aiSaving.value = true
  try {
    const res = await saveAiSecretsApi({
      llm: { ...aiDraft.llm },
      embed: { ...aiDraft.embed },
      rerank: { ...aiDraft.rerank }
    })
    syncAiDraft(res.data?.groups ?? [])
    aiEmbedDim.value = res.data?.embed_dim ?? aiEmbedDim.value
    aiResult.value = {}
    ElMessage.success('模型接入已保存（密钥加密入库，页面只留尾 4 位）')
  } finally {
    aiSaving.value = false
  }
}

/**
 * axios 的 HTTP 错误分支（4xx）reject 的是原始 AxiosError，`message` 是
 * "Request failed with status code 400" 这种；后端真正那句人话在 `response.data.message` 里。
 */
function errorMessage(error: unknown): string {
  const response = (error as { response?: { data?: { message?: string } } })?.response
  if (response?.data?.message) return response.data.message
  return error instanceof Error ? error.message : String(error)
}

async function probeAi(kind: 'llm' | 'embed' | 'rerank') {
  aiProbing.value = { ...aiProbing.value, [kind]: true }
  // 先清旧结论：不然换了地址再点测试，会看到上一次的"通过/404"停在原地
  const cleared = { ...aiResult.value }
  delete cleared[kind]
  aiResult.value = cleared
  try {
    const res = await probeAiApi({ kind, ...aiDraft[kind] })
    const result = res.data
    if (result) {
      aiResult.value = { ...aiResult.value, [kind]: { ok: result.ok, message: result.message } }
    }
  } catch (error) {
    // 400 这类"出发前就被拦住"的错误走的是 axios 的 reject，结论要写在行下，不能只弹 toast
    aiResult.value = { ...aiResult.value, [kind]: { ok: false, message: errorMessage(error) } }
  } finally {
    aiProbing.value = { ...aiProbing.value, [kind]: false }
  }
}

const changed = computed(() =>
  configs.value
    .filter(
      (row) =>
        !PROVIDER_KEYS.includes(row.config_key) &&
        draft[row.config_key] !== undefined &&
        draft[row.config_key] !== row.config_value
    )
    .map((row) => ({ config_key: row.config_key, config_value: draft[row.config_key] }))
)

/** 页面值回显用 page_value：`choice` 分不清"页面写了 local"和"没写、.env 是 local" */
function toTier(pageValue: string | null): TierValue {
  return pageValue === 'local' || pageValue === 'remote' || pageValue === 'off' ? pageValue : 'env'
}

/** 发给后端时 `env` 还原成空字符串（空 = 不覆盖） */
function fromTier(value: TierValue): ProviderChoice {
  return value === 'env' ? '' : value
}

function syncDraft(rt: RuntimeInfo) {
  providerDraft.embed_provider = toTier(rt.embed.page_value)
  providerDraft.rerank_provider = toTier(rt.rerank.page_value)
  providerDraft.fallback = rt.fallback
}

function slotTagType(slot: ProviderSlot) {
  if (slot.effective === 'off') return 'info'
  return slot.degraded ? 'warning' : 'success'
}

function sourceLabel(slot: ProviderSlot) {
  return SOURCE_LABELS[slot.source] ?? slot.source
}

async function load() {
  loading.value = true
  try {
    const [cfg, rt, ai] = await Promise.allSettled([
      listConfigsApi(),
      getRuntimeApi(),
      getAiSecretsApi()
    ])
    if (cfg.status === 'fulfilled') {
      configs.value = cfg.value.data || []
      for (const key of Object.keys(draft)) delete draft[key]
      for (const row of configs.value) draft[row.config_key] = row.config_value
    }
    if (rt.status === 'fulfilled') {
      runtime.value = rt.value.data
      syncDraft(rt.value.data)
    }
    if (ai.status === 'fulfilled') {
      syncAiDraft(ai.value.data?.groups ?? [])
      aiEmbedDim.value = ai.value.data?.embed_dim ?? 0
    }
  } finally {
    loading.value = false
  }
}

async function save() {
  const items = changed.value
  if (!items.length) {
    ElMessage.info('没有改动')
    return
  }
  saving.value = true
  try {
    const res = await updateConfigsApi(items)
    ElMessage.success(`已保存 ${res.data.changed} 项，下一次请求生效`)
    await load()
  } finally {
    saving.value = false
  }
}

async function saveProviders() {
  switching.value = true
  try {
    const res = await updateKbProvidersApi({
      embed_provider: fromTier(providerDraft.embed_provider),
      rerank_provider: fromTier(providerDraft.rerank_provider),
      fallback: providerDraft.fallback
    })
    runtime.value = res.data
    syncDraft(res.data)
    ElMessage.success('档位已应用，下一次问答就按新档执行')
    await load()
  } finally {
    switching.value = false
  }
}

function resetDraft() {
  for (const row of configs.value) draft[row.config_key] = row.config_value
}

onMounted(load)
</script>

<template>
  <el-card shadow="never">
    <div class="head">
      <span class="title">检索档位</span>
      <span class="hint">页面设置覆盖 .env；切完立刻生效（不用重启）。空 = 跟随 .env</span>
      <div class="spacer"></div>
      <el-button size="small" :loading="loading" @click="load">刷新</el-button>
      <el-button type="primary" size="small" :loading="switching" @click="saveProviders">
        应用档位
      </el-button>
    </div>

    <el-alert
      v-if="runtime && (runtime.embed.degraded || runtime.rerank.degraded)"
      type="warning"
      :closable="false"
      show-icon
      class="tip"
      title="当前有档位被降级了 —— 生效值与所选的不一致，原因看下面明细"
    />

    <el-form inline size="small" class="tier-form">
      <el-form-item label="向量档">
        <el-select v-model="providerDraft.embed_provider" style="width: 150px">
          <el-option label="跟随 .env" value="env" />
          <el-option label="本地 local" value="local" />
          <el-option label="云端 remote" value="remote" />
          <el-option label="关闭 off" value="off" />
        </el-select>
      </el-form-item>
      <el-form-item label="精排档">
        <el-select v-model="providerDraft.rerank_provider" style="width: 150px">
          <el-option label="跟随 .env" value="env" />
          <el-option label="本地 local" value="local" />
          <el-option label="云端 remote" value="remote" />
          <el-option label="关闭 off" value="off" />
        </el-select>
      </el-form-item>
      <el-form-item label="自动回退">
        <el-switch v-model="providerDraft.fallback" active-text="本地不可用时退云端" />
      </el-form-item>
    </el-form>

    <el-descriptions v-if="runtime" :column="2" border size="small">
      <el-descriptions-item label="向量生效">
        <el-tag size="small" :type="slotTagType(runtime.embed)">
          {{ KIND_LABELS[runtime.embed.effective] || runtime.embed.effective }}
        </el-tag>
        <span class="src">来源：{{ sourceLabel(runtime.embed) }}</span>
        <div v-if="runtime.embed.ready_reason" class="reason">{{ runtime.embed.ready_reason }}</div>
      </el-descriptions-item>
      <el-descriptions-item label="精排生效">
        <el-tag size="small" :type="slotTagType(runtime.rerank)">
          {{ KIND_LABELS[runtime.rerank.effective] || runtime.rerank.effective }}
        </el-tag>
        <span class="src">来源：{{ sourceLabel(runtime.rerank) }}</span>
        <div v-if="runtime.rerank.ready_reason" class="reason">
          {{ runtime.rerank.ready_reason }}
        </div>
      </el-descriptions-item>
      <el-descriptions-item label="向量模型">
        {{ runtime.embed.model }}（{{ runtime.embed_dim }} 维）
      </el-descriptions-item>
      <el-descriptions-item label="精排模型">{{ runtime.rerank.model }}</el-descriptions-item>
      <el-descriptions-item label="向量统计" :span="2">
        共 {{ runtime.vector.total }} 篇 · 已向量化 {{ runtime.vector.done }} · 过期
        {{ runtime.vector.stale }} · 失败 {{ runtime.vector.failed }} · 待处理
        {{ runtime.vector.pending }}
        <span v-if="runtime.vector.unavailable > 0">
          · 未启用 {{ runtime.vector.unavailable }}</span
        >
        <span class="src" v-if="runtime.vector.fingerprint">
          当前指纹 {{ runtime.vector.fingerprint }}
        </span>
        <span class="src" v-else>当前档位为 off，历史向量不参与检索</span>
      </el-descriptions-item>
    </el-descriptions>

    <el-alert
      v-if="runtime && runtime.vector.stale > 0"
      type="warning"
      :closable="false"
      show-icon
      class="tip stale"
      :title="`有 ${runtime.vector.stale} 篇文档的向量与当前档位不一致，已暂停参与检索，需要重灌`"
    />

    <div class="head second">
      <span class="title">模型接入</span>
      <span class="hint">
        页面值覆盖 .env；空框 = 跟随 .env（括号里就是会落到的值），就绪与否按生效值算。三组各自独立；
        密钥加密入库、只回显尾 4 位，留空 = 不改。同一家供应商时精排的 key 可以留空（沿用向量那组）
      </span>
      <div class="spacer"></div>
      <el-button type="primary" size="small" :loading="aiSaving" @click="saveAi">
        保存模型接入
      </el-button>
    </div>

    <el-alert
      v-if="aiGroups.some((group) => group.undecryptable)"
      type="warning"
      :closable="false"
      show-icon
      class="tip"
      title="有密钥解不开：换过 EAW_SECRET_KEY，旧密文作废，请在对应行重新填写"
    />

    <el-table :data="aiGroups" border size="small">
      <el-table-column label="用途" width="140">
        <template #default="{ row }">
          <div class="cfg-name">{{ row.label }}</div>
          <div class="ai-tags">
            <el-tag :type="row.ready ? 'success' : 'info'" size="small">
              {{ row.ready ? '已就绪' : '未就绪' }}
            </el-tag>
            <el-tag size="small" type="info" effect="plain">{{ aiSourceLabel(row) }}</el-tag>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="端点 base_url" min-width="240">
        <template #default="{ row }">
          <el-input
            v-model="aiDraft[row.kind].base_url"
            size="small"
            :placeholder="aiEndpointPlaceholder(row)"
          />
        </template>
      </el-table-column>
      <el-table-column label="密钥" min-width="180">
        <template #default="{ row }">
          <el-input
            v-model="aiDraft[row.kind].api_key"
            size="small"
            type="password"
            show-password
            :placeholder="aiPlaceholder(row)"
          />
        </template>
      </el-table-column>
      <el-table-column label="模型名（云端）" min-width="150">
        <template #default="{ row }">
          <el-input
            v-model="aiDraft[row.kind].model"
            size="small"
            :placeholder="aiModelPlaceholder(row)"
          />
        </template>
      </el-table-column>
      <el-table-column label="操作" width="90">
        <template #default="{ row }">
          <el-button link type="primary" :loading="aiProbing[row.kind]" @click="probeAi(row.kind)">
            测试
          </el-button>
        </template>
      </el-table-column>
    </el-table>

    <div v-for="group in aiGroups" :key="`probe-${group.kind}`" class="probe-line">
      <span
        v-if="aiResult[group.kind]"
        :class="['probe', aiResult[group.kind].ok ? 'probe-ok' : 'probe-bad']"
      >
        {{ group.label }}连通性：{{ aiResult[group.kind].message }}
      </span>
    </div>
    <div class="tip-line">
      向量维度 {{ aiEmbedDim }} 是表结构级约束（kb_chunk.embedding = vector(N)），页面只读；
      换维度要写迁移并对全库重灌。
    </div>

    <div class="head second">
      <span class="title">参数配置</span>
      <span class="hint">改完点保存，下一次请求生效（不用重启）；标「预留」的还没接进业务</span>
      <div class="spacer"></div>
      <el-button size="small" @click="resetDraft">撤销改动</el-button>
      <el-button type="primary" size="small" :loading="saving" @click="save">
        保存{{ changed.length ? `（${changed.length}）` : '' }}
      </el-button>
    </div>

    <el-alert
      type="info"
      :closable="false"
      show-icon
      class="tip"
      title="这里只放业务可调参数。模型端点和密钥在上面的「模型接入」里改：加密存库、只回显尾 4 位，不在这张表里出现。"
    />

    <el-table v-loading="loading" :data="visibleConfigs" border size="small">
      <el-table-column prop="group_label" label="分组" width="90" />
      <el-table-column label="参数" min-width="220">
        <template #default="{ row }">
          <div class="cfg-name">{{ row.name }}</div>
          <div class="cfg-key">{{ row.config_key }}</div>
        </template>
      </el-table-column>
      <el-table-column label="值" min-width="200">
        <template #default="{ row }">
          <el-input v-model="draft[row.config_key]" size="small" />
        </template>
      </el-table-column>
      <el-table-column label="类型" width="80">
        <template #default="{ row }">
          <el-tag size="small" type="info">{{ row.value_type }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="说明" min-width="280">
        <template #default="{ row }">
          <el-tag v-if="row.remark && row.remark.includes('预留')" size="small" type="warning">
            预留
          </el-tag>
          <span class="cfg-remark">{{ row.remark || '—' }}</span>
        </template>
      </el-table-column>
    </el-table>

    <div class="head second">
      <span class="title">运行环境</span>
      <span class="hint">只读回显</span>
    </div>

    <el-descriptions v-if="runtime" :column="3" border size="small">
      <el-descriptions-item label="环境">{{ runtime.app_env }}</el-descriptions-item>
      <el-descriptions-item label="应用名">{{ runtime.app_name }}</el-descriptions-item>
      <el-descriptions-item label="对话模型">{{ runtime.llm_model }}</el-descriptions-item>
      <el-descriptions-item label="温度">{{ runtime.llm_temperature }}</el-descriptions-item>
      <el-descriptions-item label="向量维度">{{ runtime.embed_dim }}</el-descriptions-item>
      <el-descriptions-item label="自动回退">{{
        runtime.fallback ? '开' : '关'
      }}</el-descriptions-item>
    </el-descriptions>
  </el-card>
</template>

<style scoped>
.head {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-bottom: 10px;
}
.head.second {
  margin-top: 18px;
}
.title {
  font-size: 16px;
  font-weight: 600;
  /* 提示文案一长，标题就被挤成两行（"模型接/入"）——标题不参与收缩 */
  flex: none;
  white-space: nowrap;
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
.tip.stale {
  margin-top: 10px;
}
.tier-form {
  margin-bottom: 4px;
}
.src {
  margin-left: 8px;
  font-size: 12px;
  color: #909399;
}
.reason {
  margin-top: 4px;
  font-size: 12px;
  color: #b88230;
  line-height: 1.5;
}
.cfg-name {
  font-size: 13px;
}
.ai-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 4px;
}
.cfg-key {
  font-size: 12px;
  color: #909399;
}
.cfg-remark {
  margin-left: 6px;
  font-size: 12px;
  color: #606266;
}
.probe-line {
  margin-top: 6px;
}
.probe {
  font-size: 12px;
  line-height: 1.5;
}
.probe-ok {
  color: #529b2e;
}
.probe-bad {
  color: #c45656;
}
.tip-line {
  margin-top: 8px;
  font-size: 12px;
  color: #909399;
  line-height: 1.6;
}
</style>
