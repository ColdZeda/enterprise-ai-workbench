<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import {
  ElAlert,
  ElButton,
  ElDrawer,
  ElInput,
  ElInputNumber,
  ElMessage,
  ElTag,
  ElTooltip
} from 'element-plus'
import { useUserStore } from '@/store/modules/user'
import {
  askApi,
  getScenesApi,
  suggestDraftApi,
  type AskResult,
  type SceneInfo
} from '@/api/assistant'

interface ChatLine {
  role: 'user' | 'assistant'
  text: string
  meta?: AskResult
}

interface FormLine {
  item_code: string
  qty: number
}

const userStore = useUserStore()

const open = ref(false)
const input = ref('')
const loading = ref(false)
const lines = ref<ChatLine[]>([])
const scenes = ref<SceneInfo[]>([])
const scenesLoaded = ref(false)
const scroller = ref<HTMLElement>()

/** 建议卡：模型不可用（或用户直接要建单）时走这条路，动线不变 */
const formVisible = ref(false)
const formLines = ref<FormLine[]>([])
const formReason = ref('')
const submitting = ref(false)

const canDraft = computed(() => userStore.hasMenu('purchase:request'))

const draftTools = computed(() => {
  const scene = scenes.value.find((item) => item.scene === 'purchase_replenish')
  return (scene?.tools ?? []).map((tool) => tool.name)
})

const quickPrompts = [
  'IT-002 库存还有多少',
  'IT-002 采购价多少',
  '有哪些待审批的采购申请',
  'IT-002 有几家供应商'
]

const scrollToBottom = async () => {
  await nextTick()
  if (scroller.value) scroller.value.scrollTop = scroller.value.scrollHeight
}

const ensureScenes = async () => {
  if (scenesLoaded.value) return
  scenesLoaded.value = true
  try {
    const res = await getScenesApi()
    scenes.value = res.data ?? []
  } catch {
    // 场景拿不到就当只有问答可用
  }
}

watch(open, async (value) => {
  if (value) {
    await ensureScenes()
    if (lines.value.length === 0) {
      // 开场白必须诚实：一个工具都没有的人，不该被告知"可以查库存"
      lines.value.push({
        role: 'assistant',
        text:
          draftTools.value.length > 0
            ? '我是这个工作台的助手。可以查库存、查历史价、查供应商、查待审批单。' +
              '要建采购申请的话，我只会生成草稿，落库由你点确认。'
            : '你当前的菜单权限下没有任何可用工具，我只能回帮助文本。' +
              '工具清单由服务端注册表按场景 ∩ 菜单码算出来，不是模型自己挑的。'
      })
    }
    await scrollToBottom()
  }
})

const send = async (text?: string) => {
  const message = (text ?? input.value).trim()
  if (!message || loading.value) return

  lines.value.push({ role: 'user', text: message })
  input.value = ''
  loading.value = true
  await scrollToBottom()

  try {
    const res = await askApi({ message })
    lines.value.push({ role: 'assistant', text: res.data.reply, meta: res.data })
  } catch {
    // 错误提示已由 axios 拦截器弹出
  } finally {
    loading.value = false
    await scrollToBottom()
  }
}

/** 从这句话里认出物料编码，预填建议表单 */
const guessItemCodes = (text: string): string[] => {
  const matches = text.match(/[A-Z]{2,4}-\d{2,5}/g)
  return matches ? Array.from(new Set(matches)) : []
}

const openForm = (seedText?: string) => {
  formVisible.value = true
  if (formLines.value.length === 0) {
    const codes = guessItemCodes(seedText ?? '')
    formLines.value = codes.length
      ? codes.map((code) => ({ item_code: code, qty: 10 }))
      : [{ item_code: '', qty: 10 }]
  }
}

const addFormLine = () => {
  formLines.value.push({ item_code: '', qty: 10 })
}

const removeFormLine = (index: number) => {
  formLines.value.splice(index, 1)
}

const submitForm = async () => {
  const items = formLines.value
    .map((line) => ({ item_code: line.item_code.trim().toUpperCase(), qty: line.qty }))
    .filter((line) => line.item_code)

  if (items.length === 0) {
    ElMessage.warning('至少填一行物料编码')
    return
  }

  submitting.value = true
  try {
    const res = await suggestDraftApi({
      items,
      reason: formReason.value.trim() || undefined
    })
    ElMessage.success(`已生成草稿 #${res.data.id}，去「待审草稿箱」看依据和明细`)
    lines.value.push({
      role: 'assistant',
      text:
        `已经把补货建议转成草稿 #${res.data.id}（金额 ${res.data.amount_hint ?? res.data.payload?.total_amount}）。` +
        `它现在还在待审状态，去草稿箱点确认才会变成采购申请。`
    })
    formVisible.value = false
    formLines.value = []
    formReason.value = ''
    await scrollToBottom()
  } catch {
    // 403（无建单权限）会由拦截器提示，同时后端已记一条失败动作
  } finally {
    submitting.value = false
  }
}

const providerLabel = (meta?: AskResult) => {
  if (!meta) return ''
  if (!meta.degraded) return '模型'
  return `规则降级${meta.fallback_reason ? `·${meta.fallback_reason}` : ''}`
}
</script>

<template>
  <div class="assistant">
    <ElTooltip content="AI 助手（只读 + 草稿）" placement="left">
      <button class="assistant__fab" type="button" @click="open = true">
        <span class="assistant__fab-icon">AI</span>
        <span class="assistant__fab-text">助手</span>
      </button>
    </ElTooltip>

    <ElDrawer v-model="open" title="AI 助手" size="480px" :with-header="true">
      <div class="assistant__body">
        <div ref="scroller" class="assistant__chat">
          <div
            v-for="(line, index) in lines"
            :key="index"
            :class="['assistant__msg', `assistant__msg--${line.role}`]"
          >
            <div class="assistant__bubble">
              <p class="assistant__text">{{ line.text }}</p>

              <div v-if="line.meta" class="assistant__meta">
                <ElTag
                  size="small"
                  :type="line.meta.degraded ? 'warning' : 'success'"
                  effect="plain"
                >
                  {{ providerLabel(line.meta) }}
                </ElTag>
                <ElTooltip
                  v-for="trace in line.meta.tool_trace"
                  :key="trace.tool"
                  :content="`policy=${trace.policy} ok=${trace.ok}`"
                >
                  <ElTag size="small" effect="plain" type="info">{{ trace.tool }}</ElTag>
                </ElTooltip>
                <ElTag v-if="line.meta.action_ids.length" size="small" effect="plain">
                  台账 #{{ line.meta.action_ids.join(', #') }}
                </ElTag>
              </div>
            </div>

            <!-- 降级：模型不可用，切成建议卡 + 表单，动线不变 -->
            <div v-if="line.meta?.degraded && index === lines.length - 1" class="assistant__card">
              <ElAlert type="warning" :closable="false" show-icon :title="'模型不可用，改用建议卡'">
                这次没有走模型（{{ line.meta.fallback_reason }}）。建议卡不需要模型也能生成草稿，
                确认流程完全一样。
              </ElAlert>
              <ElButton
                v-if="canDraft"
                type="primary"
                class="assistant__card-btn"
                @click="openForm(line.text)"
              >
                用建议卡建草稿
              </ElButton>
              <p v-else class="assistant__muted">
                你当前没有建单权限（purchase:request），这次尝试会被记进 AI 动作记录。
              </p>
            </div>
          </div>

          <div v-if="loading" class="assistant__msg assistant__msg--assistant">
            <div class="assistant__bubble assistant__bubble--loading">正在查…</div>
          </div>
        </div>

        <div v-if="formVisible" class="assistant__form">
          <h4>补货建议卡</h4>
          <p class="assistant__muted">
            只填物料编码和数量；单价、供应商、合计由后端按库里的数据算，前端算不了也不算。
          </p>
          <div v-for="(line, index) in formLines" :key="index" class="assistant__form-row">
            <ElInput v-model="line.item_code" placeholder="物料编码，如 IT-002" size="default" />
            <ElInputNumber v-model="line.qty" :min="1" :max="9999" size="default" />
            <ElButton link type="danger" size="small" @click="removeFormLine(index)">删</ElButton>
          </div>
          <ElButton link type="primary" size="small" @click="addFormLine">+ 再加一行</ElButton>
          <ElInput
            v-model="formReason"
            placeholder="补货理由（可选）"
            maxlength="60"
            class="assistant__form-reason"
          />
          <div class="assistant__form-actions">
            <ElButton type="primary" :loading="submitting" @click="submitForm">生成草稿</ElButton>
            <ElButton @click="formVisible = false">取消</ElButton>
          </div>
        </div>

        <div v-if="draftTools.length > 0" class="assistant__quick">
          <ElTag
            v-for="prompt in quickPrompts"
            :key="prompt"
            class="assistant__quick-tag"
            effect="plain"
            @click="send(prompt)"
          >
            {{ prompt }}
          </ElTag>
          <ElTag
            v-if="canDraft"
            class="assistant__quick-tag"
            type="warning"
            effect="plain"
            @click="openForm(input)"
          >
            ＋ 直接建补货草稿
          </ElTag>
        </div>

        <div class="assistant__input">
          <ElInput
            v-model="input"
            placeholder="问点什么，比如：IT-002 库存还有多少"
            :disabled="loading"
            @keyup.enter="send()"
          />
          <ElButton type="primary" :loading="loading" @click="send()">发送</ElButton>
        </div>

        <p class="assistant__foot">
          可用工具 {{ draftTools.length }} 个 · AI 没有任何写业务表的权限
        </p>
      </div>
    </ElDrawer>
  </div>
</template>

<style lang="less" scoped>
.assistant {
  &__fab {
    position: fixed;
    right: 24px;
    bottom: 96px;
    z-index: 2000;
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 10px 16px;
    color: #fff;
    cursor: pointer;
    background: linear-gradient(135deg, #409eff, #2d6cdf);
    border: none;
    border-radius: 24px;
    box-shadow: 0 6px 20px rgba(64, 158, 255, 0.4);
    transition: transform 0.2s ease;

    &:hover {
      transform: translateY(-2px);
    }
  }

  &__fab-icon {
    font-weight: 700;
    letter-spacing: 1px;
  }

  &__body {
    display: flex;
    flex-direction: column;
    height: 100%;
  }

  &__chat {
    flex: 1;
    overflow-y: auto;
    padding-right: 4px;
  }

  &__msg {
    display: flex;
    flex-direction: column;
    margin-bottom: 14px;

    &--user {
      align-items: flex-end;
    }

    &--assistant {
      align-items: flex-start;
    }
  }

  &__bubble {
    max-width: 92%;
    padding: 10px 14px;
    background: var(--el-fill-color-light);
    border-radius: 10px;

    &--loading {
      color: var(--el-text-color-secondary);
    }
  }

  &__msg--user &__bubble {
    color: #fff;
    background: var(--el-color-primary);
  }

  &__text {
    margin: 0;
    font-size: 13px;
    line-height: 1.75;
    white-space: pre-wrap;
    word-break: break-word;
  }

  &__meta {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin-top: 8px;
  }

  &__card {
    width: 100%;
    padding: 12px;
    margin-top: 10px;
    background: var(--el-bg-color);
    border: 1px dashed var(--el-color-warning);
    border-radius: 8px;
  }

  &__card-btn {
    margin-top: 10px;
    width: 100%;
  }

  &__form {
    padding: 12px;
    margin-bottom: 10px;
    background: var(--el-fill-color-lighter);
    border-radius: 8px;

    h4 {
      margin: 0 0 6px;
      font-size: 13px;
    }
  }

  &__form-row {
    display: grid;
    grid-template-columns: 1fr 130px 40px;
    gap: 8px;
    margin-bottom: 8px;
    align-items: center;
  }

  &__form-reason {
    margin-top: 8px;
  }

  &__form-actions {
    display: flex;
    gap: 8px;
    margin-top: 10px;
  }

  &__quick {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    padding: 8px 0;
  }

  &__quick-tag {
    cursor: pointer;
  }

  &__input {
    display: grid;
    grid-template-columns: 1fr 84px;
    gap: 8px;
  }

  &__muted {
    margin: 0;
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }

  &__foot {
    margin: 8px 0 0;
    font-size: 11px;
    color: var(--el-text-color-placeholder);
  }
}
</style>
