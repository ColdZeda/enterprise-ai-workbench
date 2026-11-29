<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  ElButton,
  ElDialog,
  ElForm,
  ElFormItem,
  ElInput,
  ElInputNumber,
  ElMessage,
  ElOption,
  ElSelect,
  type FormInstance
} from 'element-plus'
import { createRequestApi, type RequestLineInput } from '@/api/purchase'
import { listItemsApi, listSuppliersApi, type ItemInfo, type SupplierInfo } from '@/api/masterdata'

const props = defineProps<{ modelValue: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [boolean]; created: [number] }>()

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value)
})

const formRef = ref<FormInstance>()
const submitting = ref(false)

const suppliers = ref<SupplierInfo[]>([])
const items = ref<ItemInfo[]>([])

interface Line {
  item_id: number | undefined
  qty: number
  unit_price: number | null
  remark: string
}

const form = ref({
  supplier_id: undefined as number | undefined,
  reason: '',
  remark: '',
  lines: [{ item_id: undefined, qty: 1, unit_price: null, remark: '' }] as Line[]
})

const itemMap = computed(() => {
  const map: Record<number, ItemInfo> = {}
  for (const item of items.value) map[item.id] = item
  return map
})

/** 前端算的合计只用来给人看；落库金额由服务端按 qty × unit_price 重算 */
const previewTotal = computed(() =>
  form.value.lines.reduce((sum, line) => {
    const item = line.item_id ? itemMap.value[line.item_id] : undefined
    const price = line.unit_price ?? Number(item?.purchase_price ?? 0)
    return sum + (Number(line.qty) || 0) * price
  }, 0)
)

const loadOptions = async () => {
  if (suppliers.value.length === 0) {
    const res = await listSuppliersApi({ page: 1, page_size: 100 })
    suppliers.value = res.data?.items ?? []
  }
  if (items.value.length === 0) {
    const res = await listItemsApi({ page: 1, page_size: 100 })
    items.value = res.data?.items ?? []
  }
}

watch(
  () => props.modelValue,
  async (open) => {
    if (!open) return
    await loadOptions()
    if (form.value.lines.length === 0) {
      form.value.lines = [{ item_id: undefined, qty: 1, unit_price: null, remark: '' }]
    }
  }
)

const addLine = () => {
  form.value.lines.push({ item_id: undefined, qty: 1, unit_price: null, remark: '' })
}

const removeLine = (index: number) => {
  form.value.lines.splice(index, 1)
}

const submit = async () => {
  if (!form.value.supplier_id) {
    ElMessage.warning('先选供应商')
    return
  }
  const lines: RequestLineInput[] = form.value.lines
    .filter((line) => line.item_id)
    .map((line) => ({
      item_id: line.item_id as number,
      qty: line.qty,
      unit_price: line.unit_price === null ? undefined : line.unit_price,
      remark: line.remark || undefined
    }))

  if (lines.length === 0) {
    ElMessage.warning('至少填一行物料')
    return
  }

  submitting.value = true
  try {
    const res = await createRequestApi({
      supplier_id: form.value.supplier_id,
      reason: form.value.reason || undefined,
      remark: form.value.remark || undefined,
      items: lines
    })
    ElMessage.success(`已建草稿 ${res.data.no}，下一步提交审批`)
    emit('created', res.data.id)
    visible.value = false
    form.value = {
      supplier_id: undefined,
      reason: '',
      remark: '',
      lines: [{ item_id: undefined, qty: 1, unit_price: null, remark: '' }]
    }
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <ElDialog v-model="visible" title="新建采购申请" width="820px" destroy-on-close>
    <ElForm ref="formRef" :model="form" label-width="90px">
      <ElFormItem label="供应商" required>
        <ElSelect v-model="form.supplier_id" filterable placeholder="选供应商" class="pur-full">
          <ElOption
            v-for="supplier in suppliers"
            :key="supplier.id"
            :label="`${supplier.name}（账期 ${supplier.credit_days} 天）`"
            :value="supplier.id"
          />
        </ElSelect>
      </ElFormItem>

      <ElFormItem label="明细">
        <div class="pur-lines">
          <div v-for="(line, index) in form.lines" :key="index" class="pur-line">
            <ElSelect v-model="line.item_id" filterable placeholder="物料" class="pur-line__item">
              <ElOption
                v-for="item in items"
                :key="item.id"
                :label="`${item.code} ${item.name}`"
                :value="item.id"
              />
            </ElSelect>
            <ElInputNumber v-model="line.qty" :min="0.001" :precision="3" :step="1" />
            <ElInputNumber
              :model-value="line.unit_price ?? undefined"
              :min="0"
              :precision="4"
              placeholder="单价"
              controls-position="right"
              class="pur-line__price"
              @update:model-value="(value) => (line.unit_price = value ?? null)"
            />
            <ElInput v-model="line.remark" placeholder="备注" class="pur-line__remark" />
            <ElButton link type="danger" size="small" @click="removeLine(index)">删</ElButton>
          </div>
          <div class="pur-lines__foot">
            <ElButton link type="primary" size="small" @click="addLine">+ 加一行</ElButton>
            <span class="pur-lines__hint">
              单价留空就取物料的采购价；合计 {{ previewTotal.toFixed(2) }} 仅预览，落库由服务端重算
            </span>
          </div>
        </div>
      </ElFormItem>

      <ElFormItem label="申请理由">
        <ElInput v-model="form.reason" placeholder="比如：IT-002 低于安全线，补一个月用量" />
      </ElFormItem>
      <ElFormItem label="备注">
        <ElInput v-model="form.remark" placeholder="可选" />
      </ElFormItem>
    </ElForm>

    <template #footer>
      <ElButton @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="submitting" @click="submit">存为草稿</ElButton>
    </template>
  </ElDialog>
</template>

<style lang="less" scoped>
.pur-full {
  width: 100%;
}

.pur-lines {
  width: 100%;

  &__foot {
    display: flex;
    align-items: center;
    gap: 12px;
    margin-top: 4px;
  }

  &__hint {
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }
}

.pur-line {
  display: grid;
  grid-template-columns: 1fr 120px 130px 1fr 40px;
  gap: 8px;
  margin-bottom: 8px;
  align-items: center;

  &__item {
    min-width: 0;
  }
}
</style>
