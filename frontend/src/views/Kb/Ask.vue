<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElAlert, ElButton, ElCard, ElDrawer, ElEmpty, ElInput, ElTag } from 'element-plus'

import dayjs from 'dayjs'
import { askKbApi, KB_DEGRADED_LABEL, KB_REJECT_LABEL, listKbHistoryApi } from '@/api/kb'
import type { KbAnswer, KbHit, KbHistory } from '@/api/kb'

const question = ref('')
const asking = ref(false)
const result = ref<KbAnswer | null>(null)
const expanded = ref<number | null>(null)

/* 历史抽屉：只显示自己的（后端 `user_id` 进 WHERE，没有"看全员"的口子） */
const historyOpen = ref(false)
const historyRows = ref<KbHistory[]>([])
const historyLoading = ref(false)

async function openHistory() {
  historyOpen.value = true
  historyLoading.value = true
  try {
    const res = await listKbHistoryApi({ page: 1, page_size: 50 })
    historyRows.value = res.data.items || []
  } finally {
    historyLoading.value = false
  }
}

function reuse(text: string, rejected: boolean) {
  historyOpen.value = false
  question.value = text
  if (!rejected) ask()
}

const examples = ['撤销收货需要满足什么条件？', '应付的到期日怎么算？', 'AI 能直接帮我审批吗？']

async function ask() {
  const text = question.value.trim()
  if (!text) return
  asking.value = true
  try {
    const res = await askKbApi(text)
    result.value = res.data ?? null
    expanded.value = null
  } finally {
    asking.value = false
  }
}

function useExample(text: string) {
  question.value = text
  ask()
}

function toggle(hit: KbHit) {
  expanded.value = expanded.value === hit.chunk_id ? null : hit.chunk_id
}

const rejectText = computed(() => {
  const reason = result.value?.reason ?? 'no_hits'
  return KB_REJECT_LABEL[reason] ?? '没有找到可靠依据，已拒答'
})

const degradedText = computed(() =>
  (result.value?.degraded ?? []).map((code) => KB_DEGRADED_LABEL[code] ?? code).join('；')
)

/**
 * 切片里保留了原文的 markdown 标记（**加粗**、> 引用、# 标题），直接显示会露出星号。
 * 展示时剥掉，库里存的仍是原文，引用溯源不受影响。
 */
function plain(text: string): string {
  return text
    .replace(/^>\s?/gm, '')
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/\*\*(.+?)\*\*/g, '$1')
    .replace(/`([^`]+)`/g, '$1')
}

/** 章节路径去掉与文档标题重复的第一段 */
function sectionOf(hit: KbHit): string {
  const parts = (hit.section_path || '').split(' > ').filter(Boolean)
  if (parts[0] === hit.doc_title) parts.shift()
  return parts.join(' > ') || '（无章节）'
}
</script>

<template>
  <div class="kb-ask">
    <el-card shadow="never">
      <div class="ask-title">知识库问答</div>
      <el-input
        v-model="question"
        type="textarea"
        :rows="3"
        maxlength="200"
        show-word-limit
        placeholder="问点什么，比如：谁能审批采购申请？"
        @keydown.enter.exact.prevent="ask"
      />
      <div class="ask-actions">
        <el-button type="primary" :loading="asking" @click="ask">提问</el-button>
        <el-button @click="openHistory">我的提问记录</el-button>
        <el-button
          v-for="item in examples"
          :key="item"
          link
          type="primary"
          @click="useExample(item)"
        >
          {{ item }}
        </el-button>
      </div>
    </el-card>

    <el-card v-if="result" shadow="never" class="result-card">
      <el-alert v-if="degradedText" :title="degradedText" type="warning" :closable="false" />

      <template v-if="result.rejected">
        <el-alert
          class="reject"
          :title="rejectText"
          type="info"
          :closable="false"
          description="知识库里没有可靠依据时不会硬答。可以换个问法，或先上传相关文档。"
        />
      </template>

      <template v-else>
        <div class="answer">{{ plain(result.answer ?? '') }}</div>
        <div class="answer-meta">
          依据 {{ result.hits.length }} 条 · 拒答阈值 {{ result.threshold }}
        </div>

        <div class="hits">
          <div v-for="hit in result.hits" :key="hit.chunk_id" class="hit" @click="toggle(hit)">
            <div class="hit-head">
              <span class="hit-title">《{{ hit.doc_title }}》</span>
              <span class="hit-path">{{ sectionOf(hit) }}</span>
              <el-tag size="small" type="success">{{ hit.score.toFixed(3) }}</el-tag>
            </div>
            <div v-if="expanded === hit.chunk_id" class="hit-text">{{ plain(hit.text) }}</div>
            <div v-else class="hit-text hit-clip">{{ plain(hit.text) }}</div>
          </div>
        </div>
      </template>
    </el-card>

    <el-drawer v-model="historyOpen" title="我的提问记录" size="560px">
      <div v-loading="historyLoading">
        <el-empty v-if="!historyLoading && !historyRows.length" description="还没问过" />
        <div
          v-for="row in historyRows"
          :key="row.id"
          class="history-row"
          @click="reuse(row.question, row.rejected)"
        >
          <div class="history-head">
            <span class="history-q">{{ row.question }}</span>
            <el-tag v-if="row.rejected" size="small" type="info">已拒答</el-tag>
            <el-tag v-else size="small" type="success">已回答</el-tag>
          </div>
          <div class="history-meta">
            {{ dayjs(row.created_at).format('MM-DD HH:mm') }} · 依据 {{ row.hit_count }} 条 ·
            {{ row.cost_ms }} ms
            <template v-if="row.fallback_reason">· 降级 {{ row.fallback_reason }}</template>
          </div>
          <div class="history-a">{{ row.answer ? plain(row.answer).slice(0, 80) : '—' }}</div>
        </div>
      </div>
    </el-drawer>
  </div>
</template>

<style scoped>
.kb-ask {
  padding: 12px;
}
.ask-title {
  font-size: 16px;
  font-weight: 600;
  margin-bottom: 10px;
}
.ask-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 10px;
  flex-wrap: wrap;
}
.result-card {
  margin-top: 12px;
}
.reject {
  margin-top: 8px;
}
.answer {
  margin-top: 10px;
  padding: 12px;
  background: #f5f7fa;
  border-radius: 4px;
  white-space: pre-wrap;
  line-height: 1.7;
}
.answer-meta {
  color: #909399;
  font-size: 12px;
  margin: 8px 0;
}
.hits {
  border-top: 1px solid #ebeef5;
}
.hit {
  padding: 10px 0;
  border-bottom: 1px dashed #ebeef5;
  cursor: pointer;
}
.hit-head {
  display: flex;
  align-items: center;
  gap: 8px;
}
.hit-title {
  font-weight: 600;
}
.hit-path {
  color: #606266;
  font-size: 12px;
  flex: 1;
}
.hit-text {
  margin-top: 6px;
  white-space: pre-wrap;
  line-height: 1.6;
}
.hit-clip {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  color: #606266;
}
.history-row {
  padding: 10px 0;
  border-bottom: 1px dashed #ebeef5;
  cursor: pointer;
}
.history-head {
  display: flex;
  gap: 8px;
  align-items: center;
}
.history-q {
  font-weight: 600;
  font-size: 13px;
}
.history-meta {
  margin-top: 4px;
  font-size: 12px;
  color: #909399;
}
.history-a {
  margin-top: 4px;
  font-size: 12px;
  color: #606266;
}
</style>
