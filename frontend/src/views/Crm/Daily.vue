<script setup lang="ts">
import { onMounted, ref } from 'vue'
import {
  ElButton,
  ElCard,
  ElDatePicker,
  ElForm,
  ElFormItem,
  ElInput,
  ElInputNumber,
  ElMessage
} from 'element-plus'

import { getCrmDailyApi, saveCrmDailyApi } from '@/api/crm'

const loading = ref(false)
const saving = ref(false)
const reportDate = ref<string>(new Date().toISOString().slice(0, 10))
const form = ref({
  call_cnt: 0,
  wechat_add_cnt: 0,
  intention_cust_cnt: 0,
  visit_cnt: 0,
  experience: '',
  tomorrow_plan: ''
})
const exists = ref(false)

async function load() {
  loading.value = true
  try {
    const res = await getCrmDailyApi(reportDate.value)
    const report = res.data?.report ?? null
    exists.value = report !== null
    form.value = {
      call_cnt: report?.call_cnt ?? 0,
      wechat_add_cnt: report?.wechat_add_cnt ?? 0,
      intention_cust_cnt: report?.intention_cust_cnt ?? 0,
      visit_cnt: report?.visit_cnt ?? 0,
      experience: report?.experience ?? '',
      tomorrow_plan: report?.tomorrow_plan ?? ''
    }
  } finally {
    loading.value = false
  }
}

async function save() {
  saving.value = true
  try {
    await saveCrmDailyApi({ report_date: reportDate.value, ...form.value })
    ElMessage.success('日报已保存')
    exists.value = true
  } finally {
    saving.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="daily">
    <el-card v-loading="loading" shadow="never">
      <div class="head">
        <span class="title">销售日报</span>
        <div class="right">
          <el-date-picker
            v-model="reportDate"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="选择日期"
            :clearable="false"
            @change="load"
          />
          <el-tag :type="exists ? 'success' : 'info'" size="small">
            {{ exists ? '已填写' : '还没写' }}
          </el-tag>
        </div>
      </div>

      <div class="hint">一天一条，重复保存是覆盖。日报只统计自己的，看不到别人的。</div>

      <el-form label-width="110px" class="form">
        <el-form-item label="电话量">
          <el-input-number v-model="form.call_cnt" :min="0" :max="9999" />
        </el-form-item>
        <el-form-item label="微信添加">
          <el-input-number v-model="form.wechat_add_cnt" :min="0" :max="9999" />
        </el-form-item>
        <el-form-item label="新增意向客户">
          <el-input-number v-model="form.intention_cust_cnt" :min="0" :max="9999" />
        </el-form-item>
        <el-form-item label="约拜访 / 面访">
          <el-input-number v-model="form.visit_cnt" :min="0" :max="9999" />
        </el-form-item>
        <el-form-item label="今日心得">
          <el-input v-model="form.experience" type="textarea" :rows="3" maxlength="2000" />
        </el-form-item>
        <el-form-item label="明日计划">
          <el-input v-model="form.tomorrow_plan" type="textarea" :rows="3" maxlength="2000" />
        </el-form-item>
      </el-form>

      <el-button type="primary" :loading="saving" @click="save">保存日报</el-button>
    </el-card>
  </div>
</template>

<style scoped>
.daily {
  padding: 12px;
}
.head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.title {
  font-size: 16px;
  font-weight: 600;
}
.right {
  display: flex;
  align-items: center;
  gap: 8px;
}
.hint {
  color: #909399;
  font-size: 12px;
  margin: 8px 0 16px;
}
.form {
  max-width: 640px;
}
</style>
