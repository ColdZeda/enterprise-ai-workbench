<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import {
  ElAlert,
  ElButton,
  ElDescriptions,
  ElDescriptionsItem,
  ElInput,
  ElMessage,
  ElTable,
  ElTableColumn,
  ElTag
} from 'element-plus'

import {
  getRuntimeApi,
  listConfigsApi,
  updateConfigsApi,
  type ConfigInfo,
  type RuntimeInfo
} from '@/api/settings'

const loading = ref(false)
const saving = ref(false)
const configs = ref<ConfigInfo[]>([])
const runtime = ref<RuntimeInfo | null>(null)
/** 只提交改过的键：没动的不发，免得把别人刚改的值盖回去 */
const draft = reactive<Record<string, string>>({})

const changed = computed(() =>
  configs.value
    .filter(
      (row) => draft[row.config_key] !== undefined && draft[row.config_key] !== row.config_value
    )
    .map((row) => ({ config_key: row.config_key, config_value: draft[row.config_key] }))
)

async function load() {
  loading.value = true
  try {
    const [cfg, rt] = await Promise.allSettled([listConfigsApi(), getRuntimeApi()])
    if (cfg.status === 'fulfilled') {
      configs.value = cfg.value.data || []
      for (const key of Object.keys(draft)) delete draft[key]
      for (const row of configs.value) draft[row.config_key] = row.config_value
    }
    if (rt.status === 'fulfilled') runtime.value = rt.value.data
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

function resetDraft() {
  for (const row of configs.value) draft[row.config_key] = row.config_value
}

onMounted(load)
</script>

<template>
  <el-card shadow="never">
    <div class="head">
      <span class="title">参数配置</span>
      <span class="hint">改完点保存，下一次请求生效（不用重启）；标「预留」的还没接进业务</span>
      <div class="spacer"></div>
      <el-button size="small" :loading="loading" @click="load">刷新</el-button>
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

    <el-table v-loading="loading" :data="configs" border size="small">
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
      <span class="title">模型与环境（只读）</span>
      <span class="hint">真值在 .env，改这里无效；换 provider 要改环境变量并重启</span>
    </div>

    <el-descriptions v-if="runtime" :column="3" border size="small">
      <el-descriptions-item label="环境">{{ runtime.app_env }}</el-descriptions-item>
      <el-descriptions-item label="向量档">{{ runtime.embed_provider }}</el-descriptions-item>
      <el-descriptions-item label="精排档">{{ runtime.rerank_provider }}</el-descriptions-item>
      <el-descriptions-item label="向量模型">{{ runtime.embed_model }}</el-descriptions-item>
      <el-descriptions-item label="向量维度">{{ runtime.embed_dim }}</el-descriptions-item>
      <el-descriptions-item label="精排模型">{{ runtime.rerank_model }}</el-descriptions-item>
      <el-descriptions-item label="对话模型">{{ runtime.llm_model }}</el-descriptions-item>
      <el-descriptions-item label="温度">{{ runtime.llm_temperature }}</el-descriptions-item>
      <el-descriptions-item label="应用名">{{ runtime.app_name }}</el-descriptions-item>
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
