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
  getRuntimeApi,
  listConfigsApi,
  updateConfigsApi,
  updateKbProvidersApi,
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
    const [cfg, rt] = await Promise.allSettled([listConfigsApi(), getRuntimeApi()])
    if (cfg.status === 'fulfilled') {
      configs.value = cfg.value.data || []
      for (const key of Object.keys(draft)) delete draft[key]
      for (const row of configs.value) draft[row.config_key] = row.config_value
    }
    if (rt.status === 'fulfilled') {
      runtime.value = rt.value.data
      syncDraft(rt.value.data)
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
      title="这里只放业务可调参数。密钥、数据库口令、模型 API key 一律留在 .env——能读这张表的人就能读全部配置。"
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
.cfg-key {
  font-size: 12px;
  color: #909399;
}
.cfg-remark {
  margin-left: 6px;
  font-size: 12px;
  color: #606266;
}
</style>
