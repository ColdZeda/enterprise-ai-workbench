<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  ElButton,
  ElDialog,
  ElForm,
  ElFormItem,
  ElInput,
  ElInputNumber,
  ElMessage,
  ElMessageBox,
  ElOption,
  ElSelect,
  ElTable,
  ElTableColumn,
  ElTag
} from 'element-plus'

import {
  createDeptApi,
  deleteDeptApi,
  listDeptsApi,
  updateDeptApi,
  type DeptInfo
} from '@/api/org'

const loading = ref(false)
const saving = ref(false)
const rows = ref<DeptInfo[]>([])

const dialogVisible = ref(false)
const editingId = ref<number | null>(null)
// Element Plus 的 el-select 不接受 null 作为 modelValue：空值一律用 undefined 表示，
// 提交时再转回 null（"没有上级"在接口里是 null）
const form = ref({
  name: '',
  code: '',
  parent_id: undefined as number | undefined,
  sort_order: 0,
  status: 1,
  remark: ''
})

/** 上级部门不能选自己（也不选自己的下级——那会成环，后端也会拒绝） */
const parentOptions = computed(() => rows.value.filter((row) => row.id !== editingId.value))

function parentName(id: number | null) {
  if (!id) return '—'
  return rows.value.find((row) => row.id === id)?.name ?? `#${id}`
}

async function load() {
  loading.value = true
  try {
    const res = await listDeptsApi()
    rows.value = res.data || []
  } finally {
    loading.value = false
  }
}

function openCreate() {
  editingId.value = null
  form.value = {
    name: '',
    code: '',
    parent_id: undefined,
    sort_order: 0,
    status: 1,
    remark: ''
  }
  dialogVisible.value = true
}

function openEdit(row: DeptInfo) {
  editingId.value = row.id
  form.value = {
    name: row.name,
    code: row.code,
    parent_id: row.parent_id ?? undefined,
    sort_order: row.sort_order,
    status: row.status,
    remark: row.remark ?? ''
  }
  dialogVisible.value = true
}

async function submit() {
  if (!form.value.name.trim() || !form.value.code.trim()) {
    ElMessage.warning('名称和编码都要填')
    return
  }
  saving.value = true
  try {
    if (editingId.value) {
      // 编码是业务标识，建好就不改（改了等于换了一个部门）
      await updateDeptApi(editingId.value, {
        name: form.value.name,
        parent_id: form.value.parent_id ?? null,
        sort_order: form.value.sort_order,
        status: form.value.status,
        remark: form.value.remark
      })
      ElMessage.success('已保存')
    } else {
      await createDeptApi({
        name: form.value.name,
        code: form.value.code,
        parent_id: form.value.parent_id ?? null,
        sort_order: form.value.sort_order,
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

async function remove(row: DeptInfo) {
  try {
    await ElMessageBox.confirm(
      `删除部门「${row.name}」？部门下还有员工时后端会拒绝，届时先把人挪走。`,
      '删除部门',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  await deleteDeptApi(row.id)
  ElMessage.success('已删除')
  await load()
}

onMounted(load)
</script>

<template>
  <el-card shadow="never">
    <div class="head">
      <span class="title">部门管理</span>
      <span class="hint">只有超管能改；改部门等于改数据范围，别交给普通账号</span>
      <div class="spacer"></div>
      <el-button size="small" :loading="loading" @click="load">刷新</el-button>
      <el-button type="primary" size="small" @click="openCreate">新建部门</el-button>
    </div>

    <el-table v-loading="loading" :data="rows" border size="small" empty-text="还没有部门">
      <el-table-column prop="name" label="名称" min-width="160" />
      <el-table-column prop="code" label="编码" width="140" />
      <el-table-column label="上级" min-width="140">
        <template #default="{ row }">{{ parentName(row.parent_id) }}</template>
      </el-table-column>
      <el-table-column prop="sort_order" label="排序" width="80" />
      <el-table-column label="状态" width="90">
        <template #default="{ row }">
          <el-tag :type="row.status === 1 ? 'success' : 'info'" size="small">
            {{ row.status === 1 ? '启用' : '停用' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="remark" label="备注" min-width="180">
        <template #default="{ row }">{{ row.remark || '—' }}</template>
      </el-table-column>
      <el-table-column label="操作" width="130">
        <template #default="{ row }">
          <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
          <el-button link type="danger" @click="remove(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="dialogVisible" :title="editingId ? '编辑部门' : '新建部门'" width="460px">
      <el-form label-width="80px">
        <el-form-item label="名称">
          <el-input v-model="form.name" size="small" placeholder="如：采购部" />
        </el-form-item>
        <el-form-item label="编码">
          <el-input
            v-model="form.code"
            size="small"
            :disabled="!!editingId"
            placeholder="字母数字下划线，如 PUR"
          />
        </el-form-item>
        <el-form-item label="上级">
          <el-select v-model="form.parent_id" size="small" clearable style="width: 100%">
            <el-option v-for="item in parentOptions" :key="item.id" :label="item.name" :value="item.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="排序">
          <el-input-number v-model="form.sort_order" :min="0" :max="9999" size="small" />
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="form.status" size="small" style="width: 100%">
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
</style>
