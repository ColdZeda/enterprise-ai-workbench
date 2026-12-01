<script setup lang="ts">
import { ref } from 'vue'
import {
  ElAlert,
  ElButton,
  ElDialog,
  ElMessage,
  ElTable,
  ElTableColumn,
  ElUpload
} from 'element-plus'
import type { UploadFile } from 'element-plus'
import {
  downloadTemplateApi,
  exportCsvApi,
  importCsvApi,
  type DataIoKind,
  type ExportParams,
  type ImportResult
} from '@/api/dataio'

/**
 * 导入 / 导出三件套（客户、物料共用）。
 *
 * 为什么做成组件：两个页面要的是一模一样的东西——下载模板、传文件、看逐行错误。
 * 复制两遍的话，"错误行怎么显示"这类细节早晚会分成两个样子。
 *
 * 结果**放在弹窗里**而不是只弹 Toast：错误可能是几十行，Toast 三秒消失，
 * 用户连第一行都来不及看清（AGENTS §6 #5 的老账）。
 */
const props = withDefaults(
  defineProps<{
    kind: DataIoKind
    /** 导出时带上页面当前的筛选条件；点导出那一刻才取值 */
    exportParams?: () => ExportParams
    /** 弹窗里的一句话说明：必填什么、哪些列不给 */
    hint?: string
  }>(),
  { exportParams: undefined, hint: '' }
)

const emit = defineEmits<{ (e: 'imported', count: number): void }>()

const dialogVisible = ref(false)
const uploading = ref(false)
const exporting = ref(false)
const picked = ref<File | null>(null)
const fileName = ref('')
const result = ref<ImportResult | null>(null)

const saveBlob = (blob: Blob, filename: string) => {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}

const filenameFrom = (headers: Record<string, string>, fallback: string) => {
  const disposition = headers['content-disposition'] || headers['Content-Disposition'] || ''
  const hit = /filename="?([^";]+)"?/.exec(disposition)
  return hit ? hit[1] : fallback
}

const onTemplate = async () => {
  try {
    const res = await downloadTemplateApi(props.kind)
    saveBlob(res.data, filenameFrom(res.headers, `${props.kind}_template.csv`))
  } catch {
    // 拦截器已经弹过错误提示
  }
}

const onExport = async () => {
  exporting.value = true
  try {
    const res = await exportCsvApi(props.kind, props.exportParams?.())
    saveBlob(res.data, filenameFrom(res.headers, `${props.kind}.csv`))
    ElMessage.success('已导出')
  } catch {
    // 同上
  } finally {
    exporting.value = false
  }
}

const openImport = () => {
  picked.value = null
  fileName.value = ''
  result.value = null
  dialogVisible.value = true
}

const onPick = (file: UploadFile) => {
  picked.value = file.raw ?? null
  fileName.value = file.name
  result.value = null
}

const onSubmit = async () => {
  if (!picked.value) {
    ElMessage.warning('先选一个 CSV 文件')
    return
  }
  uploading.value = true
  try {
    const res = await importCsvApi(props.kind, picked.value)
    const data = res.data
    result.value = data
    if (data.imported > 0) {
      ElMessage.success(`导入成功 ${data.imported} 行`)
      emit('imported', data.imported)
      dialogVisible.value = false
    }
  } catch {
    // 400（缺列 / 编码不对 / 太大）的提示由拦截器统一弹
  } finally {
    uploading.value = false
  }
}
</script>

<template>
  <span class="data-io">
    <ElButton link type="primary" size="small" @click="onTemplate">下载模板</ElButton>
    <ElButton link type="primary" size="small" @click="openImport">导入</ElButton>
    <ElButton link type="primary" size="small" :loading="exporting" @click="onExport"
      >导出</ElButton
    >

    <ElDialog v-model="dialogVisible" title="批量导入" width="640px" append-to-body>
      <ElAlert type="info" :closable="false" show-icon>
        <p class="data-io__tip">
          整批全有或全无：只要有一行不合法，一条都不会写进库；改完重传即可。
        </p>
        <p v-if="hint" class="data-io__tip">{{ hint }}</p>
      </ElAlert>

      <ElUpload
        class="data-io__upload"
        drag
        accept=".csv"
        :auto-upload="false"
        :limit="1"
        :on-change="onPick"
      >
        <div class="data-io__drop">把 CSV 拖到这里，或<em>点一下选文件</em></div>
      </ElUpload>
      <p v-if="fileName" class="data-io__picked">已选：{{ fileName }}</p>

      <template v-if="result && result.error_count > 0">
        <ElAlert type="error" :closable="false" show-icon class="data-io__result">
          共 {{ result.total }} 行，{{ result.error_count }} 行有问题，没有写入任何数据。
          <template v-if="result.error_count > result.errors.length">
            （下面只列前 {{ result.errors.length }} 条）
          </template>
        </ElAlert>
        <ElTable :data="result.errors" size="small" border max-height="260">
          <ElTableColumn prop="row" label="行号" width="70" />
          <ElTableColumn prop="column" label="列" width="140" />
          <ElTableColumn prop="message" label="原因" />
        </ElTable>
      </template>

      <template #footer>
        <ElButton @click="dialogVisible = false">关闭</ElButton>
        <ElButton type="primary" :loading="uploading" @click="onSubmit">开始导入</ElButton>
      </template>
    </ElDialog>
  </span>
</template>

<style lang="less" scoped>
.data-io {
  display: inline-flex;
  align-items: center;

  &__tip {
    margin: 0;
    font-size: 12px;
    line-height: 1.6;
  }

  &__upload {
    margin-top: 12px;
  }

  &__drop {
    padding: 18px 0;
    font-size: 13px;
    color: var(--el-text-color-secondary);

    em {
      font-style: normal;
      color: var(--el-color-primary);
    }
  }

  &__picked {
    margin: 8px 0 0;
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }

  &__result {
    margin: 12px 0;
  }
}
</style>
