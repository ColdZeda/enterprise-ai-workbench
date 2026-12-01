<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  ElButton,
  ElCheckbox,
  ElCheckboxGroup,
  ElDialog,
  ElForm,
  ElFormItem,
  ElInput,
  ElMessage,
  ElMessageBox,
  ElOption,
  ElSelect,
  ElTable,
  ElTableColumn,
  ElTag
} from 'element-plus'

import {
  DATA_SCOPE_OPTIONS,
  createRoleApi,
  dataScopeLabel,
  deleteRoleApi,
  listMenuCodesApi,
  listRolesApi,
  updateRoleApi,
  type DataScope,
  type MenuCodeInfo,
  type RoleInfo
} from '@/api/org'

const loading = ref(false)
const saving = ref(false)
const rows = ref<RoleInfo[]>([])
const menuCodes = ref<MenuCodeInfo[]>([])

const dialogVisible = ref(false)
const editingId = ref<number | null>(null)
const form = ref({
  name: '',
  code: '',
  menu_codes: [] as string[],
  data_scope: 1 as DataScope,
  status: 1,
  remark: ''
})

/**
 * 只锁 `admin` 这一个角色：四个种子角色都是 `is_builtin=true`（"种子自带"的意思），
 * 按 builtin 全锁的话，采购/销售/仓管就再也改不了了——那正是这个页面要干的事。
 * admin 是超管自己持有的角色，改它的菜单码可能把所有人锁在外面。
 */
const SUPER_ROLE_CODE = 'admin'

const locked = computed(() => {
  const row = rows.value.find((item) => item.id === editingId.value)
  return row?.code === SUPER_ROLE_CODE
})

async function load() {
  loading.value = true
  try {
    const [roles, menus] = await Promise.allSettled([listRolesApi(), listMenuCodesApi()])
    if (roles.status === 'fulfilled') rows.value = roles.value.data || []
    if (menus.status === 'fulfilled') menuCodes.value = menus.value.data || []
  } finally {
    loading.value = false
  }
}

function openCreate() {
  editingId.value = null
  form.value = {
    name: '',
    code: '',
    menu_codes: ['workbench:todo'],
    data_scope: 1,
    status: 1,
    remark: ''
  }
  dialogVisible.value = true
}

function openEdit(row: RoleInfo) {
  editingId.value = row.id
  form.value = {
    name: row.name,
    code: row.code,
    menu_codes: [...row.menu_codes],
    data_scope: row.data_scope as DataScope,
    status: row.status,
    remark: row.remark ?? ''
  }
  dialogVisible.value = true
}

async function submit() {
  if (!form.value.name.trim()) {
    ElMessage.warning('角色名要填')
    return
  }
  if (!editingId.value && !form.value.code.trim()) {
    ElMessage.warning('角色编码要填（小写字母开头）')
    return
  }
  saving.value = true
  try {
    if (editingId.value) {
      await updateRoleApi(editingId.value, {
        name: form.value.name,
        menu_codes: form.value.menu_codes,
        data_scope: form.value.data_scope,
        status: form.value.status,
        remark: form.value.remark
      })
      ElMessage.success('已保存')
    } else {
      await createRoleApi({
        name: form.value.name,
        code: form.value.code,
        menu_codes: form.value.menu_codes,
        data_scope: form.value.data_scope,
        status: form.value.status,
        remark: form.value.remark
      })
      ElMessage.success('已新建')
    }
    dialogVisible.value = false
    await load()
  } finally {
    saving.value = false
  }
}

async function remove(row: RoleInfo) {
  try {
    await ElMessageBox.confirm(
      `删除角色「${row.name}」？还有员工挂着这个角色时后端会拒绝。`,
      '删除角色',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  await deleteRoleApi(row.id)
  ElMessage.success('已删除')
  await load()
}

onMounted(load)
</script>

<template>
  <el-card shadow="never">
    <div class="head">
      <span class="title">角色管理</span>
      <span class="hint">勾菜单码 + 选数据范围；只有超管能改（改角色就等于提权）</span>
      <div class="spacer"></div>
      <el-button size="small" :loading="loading" @click="load">刷新</el-button>
      <el-button type="primary" size="small" @click="openCreate">新建角色</el-button>
    </div>

    <el-table v-loading="loading" :data="rows" border size="small" empty-text="还没有角色">
      <el-table-column prop="name" label="名称" min-width="130" />
      <el-table-column prop="code" label="编码" width="140" />
      <el-table-column label="数据范围" width="110">
        <template #default="{ row }">
          <el-tag size="small" type="info">{{ dataScopeLabel(row.data_scope) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="菜单码" min-width="260">
        <template #default="{ row }">
          <span class="codes">{{ row.menu_codes.length }} 项</span>
          <span class="codes-detail">
            {{
              row.menu_codes
                .map((code) => menuCodes.find((item) => item.code === code)?.label ?? code)
                .join('、') || '—'
            }}
          </span>
        </template>
      </el-table-column>
      <el-table-column label="状态" width="90">
        <template #default="{ row }">
          <el-tag :type="row.status === 1 ? 'success' : 'info'" size="small">
            {{ row.status === 1 ? '启用' : '停用' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="130">
        <template #default="{ row }">
          <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
          <el-button link type="danger" :disabled="row.code === SUPER_ROLE_CODE" @click="remove(row)">
            删除
          </el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="dialogVisible" :title="editingId ? '编辑角色' : '新建角色'" width="620px">
      <el-form label-width="90px">
        <el-form-item label="名称">
          <el-input v-model="form.name" size="small" placeholder="如：采购员" />
        </el-form-item>
        <el-form-item label="编码">
          <el-input
            v-model="form.code"
            size="small"
            :disabled="!!editingId"
            placeholder="小写字母开头，如 buyer"
          />
        </el-form-item>
        <el-form-item label="数据范围">
          <el-select v-model="form.data_scope" size="small" style="width: 200px">
            <el-option
              v-for="item in DATA_SCOPE_OPTIONS"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
          <span class="tip">决定列表能看到哪些行；全企业 = 不按部门过滤</span>
        </el-form-item>
        <el-form-item label="菜单码">
          <el-checkbox-group v-model="form.menu_codes" :disabled="locked" class="codes-box">
            <el-checkbox v-for="item in menuCodes" :key="item.code" :value="item.code" size="small">
              {{ item.label }}
            </el-checkbox>
          </el-checkbox-group>
          <div v-if="locked" class="tip">admin 是超管自己的角色，不给改（改了可能把所有人锁在外面）</div>
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="form.status" size="small" style="width: 200px">
            <el-option label="启用" :value="1" />
            <el-option label="停用" :value="0" />
          </el-select>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="form.remark" size="small" type="textarea" :rows="2" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button size="small" @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" size="small" :loading="saving" @click="submit">保存</el-button>
      </template>
    </el-dialog>
  </el-card>
</template>

<style scoped>
.head {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-bottom: 12px;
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
.codes {
  font-size: 13px;
  margin-right: 8px;
}
.codes-detail {
  font-size: 12px;
  color: #909399;
}
.codes-box {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 2px 8px;
  max-height: 260px;
  overflow-y: auto;
  padding: 4px 0;
}
.tip {
  margin-left: 8px;
  font-size: 12px;
  color: #909399;
}
</style>
