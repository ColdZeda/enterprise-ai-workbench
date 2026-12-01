<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  ElButton,
  ElDialog,
  ElForm,
  ElFormItem,
  ElInput,
  ElMessage,
  ElMessageBox,
  ElOption,
  ElPagination,
  ElSelect,
  ElTable,
  ElTableColumn,
  ElTag
} from 'element-plus'

import {
  createUserApi,
  dataScopeLabel,
  deleteUserApi,
  listDeptsApi,
  listRolesApi,
  listUsersApi,
  resetUserPasswordApi,
  updateUserApi,
  type DeptInfo,
  type RoleInfo,
  type UserInfo
} from '@/api/org'

const loading = ref(false)
const saving = ref(false)
const rows = ref<UserInfo[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)

const depts = ref<DeptInfo[]>([])
const roles = ref<RoleInfo[]>([])

// el-select 的 modelValue 不接受 null：空值统一用 undefined，提交时再转回 null
const query = ref<{ keyword: string; dept_id: number | undefined; status: number | undefined }>({
  keyword: '',
  dept_id: undefined,
  status: undefined
})

const dialogVisible = ref(false)
const editingId = ref<number | null>(null)
const form = ref({
  username: '',
  password: '',
  real_name: '',
  dept_id: undefined as number | undefined,
  role_ids: [] as number[],
  phone: '',
  email: '',
  status: 1,
  remark: ''
})

const pwdVisible = ref(false)
const pwdTarget = ref<UserInfo | null>(null)
const newPassword = ref('')

const deptName = computed(() => (id: number | null) => {
  if (!id) return '—'
  return depts.value.find((item) => item.id === id)?.name ?? `#${id}`
})

function roleNames(ids: number[]) {
  if (!ids.length) return '—'
  return ids.map((id) => roles.value.find((role) => role.id === id)?.name ?? `#${id}`).join('、')
}

/** 数据范围是角色的属性，员工身上只是把它显示出来（取最宽的那个） */
function scopeOf(user: UserInfo) {
  const scopes = user.role_ids
    .map((id) => roles.value.find((role) => role.id === id)?.data_scope ?? 1)
    .filter((value) => typeof value === 'number')
  return scopes.length ? dataScopeLabel(Math.max(...scopes)) : '—'
}

async function load() {
  loading.value = true
  try {
    const res = await listUsersApi({
      page: page.value,
      page_size: pageSize.value,
      keyword: query.value.keyword || undefined,
      dept_id: query.value.dept_id,
      status: query.value.status
    })
    rows.value = res.data?.items ?? []
    total.value = res.data?.total ?? 0
  } finally {
    loading.value = false
  }
}

async function loadDicts() {
  const [deptRes, roleRes] = await Promise.allSettled([listDeptsApi(), listRolesApi()])
  if (deptRes.status === 'fulfilled') depts.value = deptRes.value.data || []
  if (roleRes.status === 'fulfilled') roles.value = roleRes.value.data || []
}

function search() {
  page.value = 1
  void load()
}

function openCreate() {
  editingId.value = null
  form.value = {
    username: '',
    password: '',
    real_name: '',
    dept_id: undefined,
    role_ids: [],
    phone: '',
    email: '',
    status: 1,
    remark: ''
  }
  dialogVisible.value = true
}

function openEdit(row: UserInfo) {
  editingId.value = row.id
  form.value = {
    username: row.username,
    password: '',
    real_name: row.real_name,
    dept_id: row.dept_id ?? undefined,
    role_ids: [...row.role_ids],
    phone: row.phone ?? '',
    email: row.email ?? '',
    status: row.status,
    remark: ''
  }
  dialogVisible.value = true
}

async function submit() {
  if (!form.value.real_name.trim()) {
    ElMessage.warning('姓名要填')
    return
  }
  saving.value = true
  try {
    if (editingId.value) {
      await updateUserApi(editingId.value, {
        real_name: form.value.real_name,
        dept_id: form.value.dept_id ?? null,
        role_ids: form.value.role_ids,
        phone: form.value.phone || null,
        email: form.value.email || null,
        status: form.value.status
      })
      ElMessage.success('已保存')
    } else {
      if (!form.value.username.trim()) {
        ElMessage.warning('账号要填')
        return
      }
      if (form.value.password.length < 8) {
        ElMessage.warning('口令至少 8 位')
        return
      }
      await createUserApi({
        username: form.value.username,
        password: form.value.password,
        real_name: form.value.real_name,
        dept_id: form.value.dept_id ?? null,
        role_ids: form.value.role_ids,
        phone: form.value.phone || null,
        email: form.value.email || null,
        status: form.value.status
      })
      ElMessage.success('已新建')
    }
    dialogVisible.value = false
    await load()
  } finally {
    saving.value = false
  }
}

function openReset(row: UserInfo) {
  pwdTarget.value = row
  newPassword.value = ''
  pwdVisible.value = true
}

async function submitReset() {
  if (!pwdTarget.value) return
  if (newPassword.value.length < 8) {
    ElMessage.warning('口令至少 8 位')
    return
  }
  // 口令由管理员自己输入，后端不生成随机串回显（D-030）
  await resetUserPasswordApi(pwdTarget.value.id, newPassword.value)
  ElMessage.success('口令已重置，该账号需要重新登录')
  pwdVisible.value = false
}

async function toggleStatus(row: UserInfo) {
  const next = row.status === 1 ? 0 : 1
  await updateUserApi(row.id, { status: next })
  ElMessage.success(next === 1 ? '已启用' : '已停用')
  await load()
}

async function remove(row: UserInfo) {
  try {
    await ElMessageBox.confirm(`删除员工「${row.real_name}（${row.username}）」？`, '删除员工', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  await deleteUserApi(row.id)
  ElMessage.success('已删除')
  await load()
}

onMounted(async () => {
  await loadDicts()
  await load()
})
</script>

<template>
  <el-card shadow="never">
    <div class="head">
      <span class="title">员工管理</span>
      <span class="hint">只有超管能改；「是否合伙人」只读，开关在合伙人模块里</span>
      <div class="spacer"></div>
      <el-button type="primary" size="small" @click="openCreate">新建员工</el-button>
    </div>

    <div class="filters">
      <el-input
        v-model="query.keyword"
        placeholder="姓名 / 账号"
        size="small"
        clearable
        style="width: 160px"
        @keyup.enter="search"
      />
      <el-select v-model="query.dept_id" placeholder="部门" size="small" clearable style="width: 140px">
        <el-option v-for="item in depts" :key="item.id" :label="item.name" :value="item.id" />
      </el-select>
      <el-select v-model="query.status" placeholder="状态" size="small" clearable style="width: 110px">
        <el-option label="启用" :value="1" />
        <el-option label="停用" :value="0" />
      </el-select>
      <el-button size="small" type="primary" @click="search">查询</el-button>
      <el-button size="small" :loading="loading" @click="load">刷新</el-button>
    </div>

    <el-table v-loading="loading" :data="rows" border size="small" empty-text="没有符合条件的员工">
      <el-table-column label="姓名" min-width="130">
        <template #default="{ row }">
          {{ row.real_name }}
          <el-tag v-if="row.is_super" size="small" type="danger" class="tiny">超管</el-tag>
          <el-tag v-if="row.is_partner" size="small" type="warning" class="tiny">合伙人</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="username" label="账号" width="120" />
      <el-table-column label="部门" width="110">
        <template #default="{ row }">{{ deptName(row.dept_id) }}</template>
      </el-table-column>
      <el-table-column label="角色" min-width="170">
        <template #default="{ row }">{{ roleNames(row.role_ids) }}</template>
      </el-table-column>
      <el-table-column label="数据范围" width="100">
        <template #default="{ row }">{{ scopeOf(row) }}</template>
      </el-table-column>
      <el-table-column label="状态" width="80">
        <template #default="{ row }">
          <el-tag :type="row.status === 1 ? 'success' : 'info'" size="small">
            {{ row.status === 1 ? '启用' : '停用' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="230">
        <template #default="{ row }">
          <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
          <el-button link type="primary" @click="openReset(row)">重置口令</el-button>
          <el-button link type="warning" @click="toggleStatus(row)">
            {{ row.status === 1 ? '停用' : '启用' }}
          </el-button>
          <el-button link type="danger" :disabled="row.is_super" @click="remove(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-pagination
      v-if="total > 0"
      v-model:current-page="page"
      v-model:page-size="pageSize"
      class="pager"
      layout="total, prev, pager, next"
      :total="total"
      @current-change="load"
    />

    <el-dialog
      v-model="dialogVisible"
      :title="editingId ? '编辑员工' : '新建员工'"
      width="520px"
    >
      <el-form label-width="80px">
        <el-form-item label="账号">
          <el-input
            v-model="form.username"
            size="small"
            :disabled="!!editingId"
            placeholder="登录名，建好不改"
          />
        </el-form-item>
        <el-form-item v-if="!editingId" label="初始口令">
          <el-input
            v-model="form.password"
            size="small"
            type="password"
            show-password
            placeholder="至少 8 位；建好后让本人自己改"
          />
        </el-form-item>
        <el-form-item label="姓名">
          <el-input v-model="form.real_name" size="small" />
        </el-form-item>
        <el-form-item label="部门">
          <el-select v-model="form.dept_id" size="small" clearable style="width: 100%">
            <el-option v-for="item in depts" :key="item.id" :label="item.name" :value="item.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="角色">
          <el-select v-model="form.role_ids" size="small" multiple style="width: 100%">
            <el-option
              v-for="item in roles"
              :key="item.id"
              :label="`${item.name}（${dataScopeLabel(item.data_scope)}）`"
              :value="item.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="手机">
          <el-input v-model="form.phone" size="small" />
        </el-form-item>
        <el-form-item label="邮箱">
          <el-input v-model="form.email" size="small" />
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="form.status" size="small" style="width: 160px">
            <el-option label="启用" :value="1" />
            <el-option label="停用" :value="0" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button size="small" @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" size="small" :loading="saving" @click="submit">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="pwdVisible" title="重置口令" width="420px">
      <p class="pwd-tip">
        给「{{ pwdTarget?.real_name }}（{{ pwdTarget?.username }}）」设一个新口令。
        重置后该账号会被踢下线，需要重新登录。
      </p>
      <el-input
        v-model="newPassword"
        size="small"
        type="password"
        show-password
        placeholder="至少 8 位，由你输入（不生成随机串）"
      />
      <template #footer>
        <el-button size="small" @click="pwdVisible = false">取消</el-button>
        <el-button type="primary" size="small" @click="submitReset">确定重置</el-button>
      </template>
    </el-dialog>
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
.filters {
  display: flex;
  gap: 8px;
  margin-bottom: 10px;
}
.tiny {
  margin-left: 6px;
}
.pager {
  margin-top: 12px;
  justify-content: flex-end;
}
.pwd-tip {
  margin: 0 0 10px;
  font-size: 13px;
  color: #606266;
  line-height: 1.6;
}
</style>
