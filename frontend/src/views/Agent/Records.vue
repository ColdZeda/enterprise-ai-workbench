<script setup lang="ts">
import { onMounted, ref } from 'vue'
import {
  ElButton,
  ElDrawer,
  ElOption,
  ElPagination,
  ElSelect,
  ElTable,
  ElTableColumn,
  ElTag
} from 'element-plus'

import dayjs from 'dayjs'
import { listAgentRecordsApi, type AgentRecordInfo } from '@/api/agent'

const loading = ref(false)
const rows = ref<AgentRecordInfo[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const status = ref('')
const detail = ref<AgentRecordInfo | null>(null)
const drawerOpen = ref(false)

async function load() {
  loading.value = true
  try {
    const res = await listAgentRecordsApi({
      status: status.value || undefined,
      page: page.value,
      page_size: pageSize.value
    })
    rows.value = res.data.items || []
    total.value = res.data.total || 0
  } finally {
    loading.value = false
  }
}

function search() {
  page.value = 1
  load()
}

function open(row: AgentRecordInfo) {
  detail.value = row
  drawerOpen.value = true
}

onMounted(load)
</script>

<template>
  <el-card shadow="never">
    <div class="head">
      <span class="title">执行记录</span>
      <span class="hint">每次试跑一行；进抽屉能看到每一步的工具、参数、耗时与结果摘要</span>
      <div class="spacer"></div>
      <el-select v-model="status" placeholder="状态" size="small" clearable style="width: 120px" @change="search">
        <el-option label="成功" value="success" />
        <el-option label="失败" value="failed" />
        <el-option label="进行中" value="running" />
      </el-select>
      <el-button size="small" type="primary" @click="search">查询</el-button>
    </div>

    <el-table v-loading="loading" :data="rows" border size="small" @row-click="open">
      <el-table-column label="时间" width="150">
        <template #default="{ row }">{{ dayjs(row.started_at).format('MM-DD HH:mm:ss') }}</template>
      </el-table-column>
      <el-table-column prop="config_name" label="智能体" min-width="160" />
      <el-table-column label="形态" width="90">
        <template #default="{ row }">
          <el-tag size="small" type="info">{{ row.mode === 'advanced' ? '高级' : '简易' }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="input_text" label="输入" min-width="180" show-overflow-tooltip />
      <el-table-column label="步骤" width="70">
        <template #default="{ row }">{{ row.steps.length }}</template>
      </el-table-column>
      <el-table-column label="状态" width="90">
        <template #default="{ row }">
          <el-tag size="small" :type="row.status === 'success' ? 'success' : 'danger'">
            {{ row.status }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="模型" width="110">
        <template #default="{ row }">
          {{ row.provider }}
          <el-tag v-if="row.fallback_reason" size="small" type="warning">降级</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="耗时" width="80">
        <template #default="{ row }">{{ row.cost_ms }} ms</template>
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
        @size-change="search"
      />
    </div>

    <el-drawer v-model="drawerOpen" :title="`试跑详情：${detail?.config_name || ''}`" size="680px">
      <template v-if="detail">
        <div class="meta">
          <el-tag size="small" :type="detail.status === 'success' ? 'success' : 'danger'">
            {{ detail.status }}
          </el-tag>
          <span class="hint">
            {{ dayjs(detail.started_at).format('YYYY-MM-DD HH:mm:ss') }} ·
            {{ detail.cost_ms }} ms · provider={{ detail.provider }}
          </span>
        </div>
        <p class="input">输入：{{ detail.input_text }}</p>

        <el-table :data="detail.steps" border size="small">
          <el-table-column prop="seq" label="#" width="44" />
          <el-table-column prop="tool" label="工具" width="170" />
          <el-table-column label="参数" min-width="150">
            <template #default="{ row }">
              <code class="args">{{ JSON.stringify(row.args) }}</code>
            </template>
          </el-table-column>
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

        <h4>输出</h4>
        <pre class="output">{{ detail.output }}</pre>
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
.spacer {
  flex: 1;
}
.foot {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
}
.meta {
  display: flex;
  gap: 10px;
  align-items: center;
}
.input {
  font-size: 13px;
  color: #606266;
}
.args {
  font-size: 12px;
  color: #606266;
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
