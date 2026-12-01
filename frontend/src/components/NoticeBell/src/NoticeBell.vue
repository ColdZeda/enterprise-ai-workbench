<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElBadge, ElButton, ElEmpty, ElPopover, ElScrollbar, ElTag, ElTooltip } from 'element-plus'
import { Icon } from '@/components/Icon'
import dayjs from 'dayjs'
import {
  listNoticesApi,
  readAllNoticesApi,
  readNoticeApi,
  unreadCountApi,
  type NoticeInfo
} from '@/api/notice'

/**
 * 顶栏铃铛。
 *
 * 3C 只做铃铛，不做完整的消息中心页（plan 附录 A 把那一页排在期四）。
 * 未读数 60 秒轮询一次；打开面板时强制拉一遍列表——**不靠 keep-alive 的 onMounted**，
 * 那个在切路由时根本不会重跑（AGENTS §5 #11）。
 */
const unread = ref(0)
const notices = ref<NoticeInfo[]>([])
const loading = ref(false)
const open = ref(false)
const router = useRouter()

let timer: ReturnType<typeof setInterval> | null = null

const loadUnread = async () => {
  try {
    const res = await unreadCountApi()
    unread.value = res.data?.unread ?? 0
  } catch {
    // 未登录 / 网络抖动都不该在顶栏弹红条
  }
}

const loadList = async () => {
  loading.value = true
  try {
    const res = await listNoticesApi({ page: 1, page_size: 10 })
    notices.value = res.data?.items ?? []
  } catch {
    notices.value = []
  } finally {
    loading.value = false
  }
}

/** 展开面板时同时刷新列表与未读数。
 *
 * 早先用 `@update:visible` 做这件事，实测不触发——点击是打在外层 div 上的，
 * ElPopover 自己的 `trigger="click"` 不会为受控的 `visible` 再发一次事件。
 * 所以直接 watch 自己的状态，别依赖组件事件（打开面板却看到"暂无消息"就是它）。 */
watch(open, async (value) => {
  if (!value) return
  await Promise.all([loadList(), loadUnread()])
})

const markOne = async (row: NoticeInfo) => {
  if (row.is_read === 1) return
  try {
    await readNoticeApi(row.id)
    row.is_read = 1
    unread.value = Math.max(0, unread.value - 1)
  } catch {
    // 失败就保持原样，下一次拉列表会纠正
  }
}

const markAll = async () => {
  try {
    const res = await readAllNoticesApi()
    const changed = res.data?.changed ?? 0
    if (changed > 0) {
      notices.value.forEach((row) => (row.is_read = 1))
      unread.value = 0
    }
  } catch {
    // 同上
  }
}

onMounted(async () => {
  await loadUnread()
  timer = setInterval(loadUnread, 60_000)
  // 消息中心读过之后立刻刷角标，不用干等这一分钟的轮询
  window.addEventListener('eaw:notice-read', loadUnread)
})

onBeforeUnmount(() => {
  if (timer) clearInterval(timer)
  window.removeEventListener('eaw:notice-read', loadUnread)
})

/** 去消息中心整页：这是"菜单外"那一页的唯一入口 */
const goAll = () => {
  open.value = false
  router.push('/notice/index')
}
</script>

<template>
  <ElPopover
    :visible="open"
    placement="bottom-end"
    :width="380"
    trigger="click"
    popper-class="notice-bell__popper"
  >
    <template #reference>
      <div class="notice-bell" @click="open = !open">
        <ElTooltip content="站内消息" placement="bottom">
          <span class="notice-bell__icon">
            <ElBadge :value="unread" :hidden="unread === 0" :max="99">
              <Icon :size="18" icon="vi-ant-design:bell-outlined" />
            </ElBadge>
          </span>
        </ElTooltip>
      </div>
    </template>

    <div class="notice-bell__head">
      <span>站内消息</span>
      <span class="notice-bell__ops">
        <ElButton link type="primary" size="small" @click="goAll">查看全部</ElButton>
        <ElButton link type="primary" size="small" :disabled="unread === 0" @click="markAll">
          全部已读
        </ElButton>
      </span>
    </div>

    <ElEmpty v-if="!loading && notices.length === 0" description="暂时没有消息" :image-size="60" />
    <ElScrollbar v-else max-height="360px">
      <ul v-loading="loading" class="notice-bell__list">
        <li
          v-for="row in notices"
          :key="row.id"
          :class="{ 'is-unread': row.is_read === 0 }"
          @click="markOne(row)"
        >
          <div class="notice-bell__title">
            <ElTag v-if="row.biz_type_label" size="small" effect="plain">{{
              row.biz_type_label
            }}</ElTag>
            <span>{{ row.title }}</span>
          </div>
          <p class="notice-bell__content">{{ row.content }}</p>
          <span class="notice-bell__time">{{ dayjs(row.created_at).format('MM-DD HH:mm') }}</span>
        </li>
      </ul>
    </ElScrollbar>
  </ElPopover>
</template>

<style lang="less" scoped>
.notice-bell {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 100%;
  cursor: pointer;

  &__icon {
    display: inline-flex;
    color: var(--top-header-text-color);
  }

  &__head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding-bottom: 8px;
    margin-bottom: 4px;
    font-weight: 600;
    border-bottom: 1px solid var(--el-border-color-lighter);
  }

  &__ops {
    display: inline-flex;
    gap: 4px;
    align-items: center;
  }

  &__list {
    padding: 0;
    margin: 0;
    list-style: none;

    li {
      padding: 8px 6px;
      border-bottom: 1px dashed var(--el-border-color-lighter);
      cursor: pointer;

      &:last-child {
        border-bottom: none;
      }

      &:hover {
        background: var(--el-fill-color-light);
      }

      &.is-unread .notice-bell__title span:last-child {
        font-weight: 600;
      }
    }
  }

  &__title {
    display: flex;
    gap: 6px;
    align-items: center;
    font-size: 13px;
  }

  &__content {
    margin: 4px 0 0;
    font-size: 12px;
    line-height: 1.5;
    color: var(--el-text-color-secondary);
    white-space: pre-wrap;
  }

  &__time {
    font-size: 11px;
    color: var(--el-text-color-placeholder);
  }
}
</style>
