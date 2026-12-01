<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  ElButton,
  ElCard,
  ElDrawer,
  ElMessage,
  ElPagination,
  ElRadioButton,
  ElRadioGroup,
  ElTable,
  ElTableColumn,
  ElTag
} from 'element-plus'
import dayjs from 'dayjs'
import { listNoticesApi, readAllNoticesApi, readNoticeApi, type NoticeInfo } from '@/api/notice'
import { useUserStore } from '@/store/modules/user'

/**
 * 消息中心整页（3C 只有铃铛，这一页是 4C-2 补的）。
 *
 * 三个约定，别随手改：
 * 1. **不挂菜单码**：消息是"登录用户看自己的东西"，和菜单权限无关（后端 `/notice`
 *    一直如此，越权由 `receive_user_id` 卡住）。所以路由放 constantRouterMap，
 *    侧栏不出现，入口是铃铛上的「查看全部」——`plan.md` 原话就是"菜单外的消息中心"。
 * 2. **点开即已读**：抽屉一开就是读过，不用再点一个"标记已读"。未读数靠自定义事件
 *    通知铃铛刷新，不然要干等 60 秒轮询。
 * 3. **跳业务前先查码**：没有目标页的码就明说"无权访问"，不把人送进 404。
 */
const router = useRouter()
const userStore = useUserStore()

const loading = ref(false)
const rows = ref<NoticeInfo[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const scope = ref<'unread' | 'all'>('unread')

const drawerVisible = ref(false)
const current = ref<NoticeInfo | null>(null)

/** 消息业务类型 → 页面。路径照 `router/index.ts` 抄的，不是凭印象写的。 */
const BIZ_ROUTE: Record<string, { path: string; menu: string }> = {
  prod_work_order: { path: '/prod/work-orders', menu: 'prod:workorder' },
  partner_settle: { path: '/partner/index', menu: 'partner:settle' },
  biz_risk: { path: '/workbench/todo', menu: 'workbench:todo' },
  agent_task: { path: '/agent/tasks', menu: 'agent:task' },
  so_order: { path: '/sales/orders', menu: 'so:order' }
}

const currentTarget = computed(() =>
  current.value?.biz_type ? BIZ_ROUTE[current.value.biz_type] : undefined
)

const canGo = computed(() => {
  const target = currentTarget.value
  return !!target && userStore.hasMenu(target.menu)
})

async function load() {
  loading.value = true
  try {
    const res = await listNoticesApi({
      is_read: scope.value === 'unread' ? 0 : undefined,
      page: page.value,
      page_size: pageSize.value
    })
    rows.value = res.data?.items ?? []
    total.value = res.data?.total ?? 0
  } finally {
    loading.value = false
  }
}

function search() {
  page.value = 1
  load()
}

function tellBell() {
  // 铃铛监听这个事件重拉未读数（见 NoticeBell.vue）
  window.dispatchEvent(new Event('eaw:notice-read'))
}

async function readOne(row: NoticeInfo) {
  if (row.is_read === 0) {
    try {
      await readNoticeApi(row.id)
      row.is_read = 1
      tellBell()
    } catch {
      // 失败就保持未读，下一次刷新会纠正
    }
  }
  current.value = row
  drawerVisible.value = true
}

async function readAll() {
  const res = await readAllNoticesApi()
  const changed = res.data?.changed ?? 0
  ElMessage.success(changed > 0 ? `已把 ${changed} 条标为已读` : '本来就没有未读消息')
  tellBell()
  await load()
}

function goBiz() {
  const target = currentTarget.value
  if (!target) {
    ElMessage.info('这条消息没有关联的业务页面')
    return
  }
  if (!userStore.hasMenu(target.menu)) {
    ElMessage.warning('消息关联的业务页面你没有访问权限')
    return
  }
  drawerVisible.value = false
  router.push(target.path)
}

onMounted(load)
</script>

<template>
  <el-card shadow="never">
    <div class="head">
      <span class="title">消息中心</span>
      <span class="hint">站内消息按收件人隔离，跟菜单权限无关；点开一条就算读过</span>
      <div class="spacer"></div>
      <el-radio-group v-model="scope" size="small" @change="search">
        <el-radio-button value="unread">未读</el-radio-button>
        <el-radio-button value="all">全部</el-radio-button>
      </el-radio-group>
      <el-button size="small" :loading="loading" @click="load">刷新</el-button>
      <el-button type="primary" size="small" @click="readAll">全部已读</el-button>
    </div>

    <el-table v-loading="loading" :data="rows" border size="small" @row-click="readOne">
      <el-table-column label="标题" min-width="240">
        <template #default="{ row }">
          <span class="dot" :class="{ 'is-unread': row.is_read === 0 }"></span>
          <span :class="{ 'is-unread': row.is_read === 0 }">{{ row.title }}</span>
        </template>
      </el-table-column>
      <el-table-column label="类型" width="110">
        <template #default="{ row }">
          <el-tag v-if="row.biz_type" size="small" effect="plain">{{ row.biz_type_label }}</el-tag>
          <span v-else class="muted">系统</span>
        </template>
      </el-table-column>
      <el-table-column label="内容" min-width="320" show-overflow-tooltip>
        <template #default="{ row }">
          <span class="content">{{ row.content }}</span>
        </template>
      </el-table-column>
      <el-table-column label="时间" width="160">
        <template #default="{ row }">{{
          dayjs(row.created_at).format('YYYY-MM-DD HH:mm')
        }}</template>
      </el-table-column>
      <el-table-column label="状态" width="90">
        <template #default="{ row }">
          <el-tag v-if="row.is_read === 0" type="danger" size="small">未读</el-tag>
          <span v-else class="muted">已读</span>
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
        @size-change="search"
      />
    </div>

    <el-drawer v-model="drawerVisible" :title="current?.title ?? '消息详情'" size="520px">
      <template v-if="current">
        <div class="meta">
          <el-tag v-if="current.biz_type" size="small" effect="plain">
            {{ current.biz_type_label }}
          </el-tag>
          <span class="muted">{{ dayjs(current.created_at).format('YYYY-MM-DD HH:mm:ss') }}</span>
        </div>
        <p class="body">{{ current.content }}</p>
        <el-button
          v-if="current.biz_type"
          type="primary"
          size="small"
          :disabled="!canGo"
          @click="goBiz"
          >去看关联单据</el-button
        >
        <p v-if="current.biz_type && !canGo" class="muted go-tip">
          你的账号没有该业务页面的权限，按钮置灰（不是坏了）
        </p>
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
.dot {
  display: inline-block;
  width: 6px;
  height: 6px;
  margin-right: 6px;
  vertical-align: middle;
  background: #dcdfe6;
  border-radius: 50%;
}
.dot.is-unread {
  background: var(--el-color-danger);
}
.is-unread {
  font-weight: 600;
}
.content {
  color: #606266;
}
.muted {
  font-size: 12px;
  color: #909399;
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
  margin-bottom: 12px;
}
.body {
  font-size: 14px;
  line-height: 1.8;
  color: #303133;
  white-space: pre-wrap;
}
.go-tip {
  margin-top: 8px;
}
</style>
