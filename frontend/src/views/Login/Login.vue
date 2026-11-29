<script setup lang="ts">
import { reactive, ref, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ElButton,
  ElCheckbox,
  ElForm,
  ElFormItem,
  ElInput,
  ElAlert,
  ElTag,
  type FormInstance,
  type FormRules
} from 'element-plus'
import { useUserStore } from '@/store/modules/user'
import { usePermissionStore } from '@/store/modules/permission'

const router = useRouter()
const route = useRoute()

const userStore = useUserStore()
const permissionStore = usePermissionStore()

const formRef = ref<FormInstance>()
const loading = ref(false)
const remember = ref(true)

const formData = reactive({
  username: '',
  password: ''
})

const rules: FormRules = {
  username: [{ required: true, message: '请输入账号', trigger: 'blur' }],
  password: [{ required: true, message: '请输入口令', trigger: 'blur' }]
}

// 只记住账号，不记住口令——口令永远不落 localStorage
onMounted(() => {
  const saved = userStore.getLoginInfo
  if (saved?.username) {
    formData.username = saved.username
    remember.value = true
  }
})

const signIn = async () => {
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return

  loading.value = true
  try {
    const identity = await userStore.login({
      username: formData.username.trim(),
      password: formData.password
    })

    userStore.setRememberMe(remember.value)
    userStore.setLoginInfo(remember.value ? { username: formData.username.trim() } : undefined)

    // 菜单码来自登录响应；路由表按它重建，不按角色名猜
    await permissionStore.generateRoutesByMenus(identity.menu_codes)
    permissionStore.getAddRouters.forEach((item) => {
      router.addRoute(item as never)
    })
    permissionStore.setIsAddRouters(true)

    const redirect =
      (route.query.redirect as string) || permissionStore.getAddRouters[0]?.path || '/'
    await router.push(redirect)
  } finally {
    loading.value = false
  }
}

const fillDemo = (username: string) => {
  formData.username = username
  formData.password = 'Eaw@2026demo'
}
</script>

<template>
  <div class="login-page">
    <div class="login-page__brand">
      <div class="login-page__brand-inner">
        <h1>企业 AI 工作台</h1>
        <p class="login-page__sub">AI-ERP · 采购补货</p>

        <ul class="login-page__points">
          <li>
            <span class="dot" />
            问一句就能查到库存、历史价、待审批单
          </li>
          <li>
            <span class="dot" />
            AI 只会生成草稿，<b>落库必须人点确认</b>
          </li>
          <li>
            <span class="dot" />
            每一笔 AI 动作都留台账：工具、参数、耗时、降级原因
          </li>
        </ul>

        <div class="login-page__tags">
          <ElTag effect="dark" type="info" size="small">无写权限</ElTag>
          <ElTag effect="dark" type="info" size="small">不审批</ElTag>
          <ElTag effect="dark" type="info" size="small">不删数据</ElTag>
        </div>
      </div>
    </div>

    <div class="login-page__panel">
      <div class="login-page__card">
        <h2>登录</h2>
        <p class="login-page__hint">令牌只存在 httpOnly cookie 里，页面脚本读不到</p>

        <ElForm
          ref="formRef"
          :model="formData"
          :rules="rules"
          label-position="top"
          size="large"
          hide-required-asterisk
          @keyup.enter="signIn"
        >
          <ElFormItem label="账号" prop="username">
            <ElInput v-model="formData.username" placeholder="admin / buyer01 / sales01 / wh01" />
          </ElFormItem>
          <ElFormItem label="口令" prop="password">
            <ElInput
              v-model="formData.password"
              type="password"
              show-password
              placeholder="请输入口令"
            />
          </ElFormItem>
          <ElFormItem>
            <ElCheckbox v-model="remember">记住账号</ElCheckbox>
          </ElFormItem>
          <ElFormItem>
            <ElButton type="primary" class="login-page__submit" :loading="loading" @click="signIn">
              登 录
            </ElButton>
          </ElFormItem>
        </ElForm>

        <ElAlert type="info" :closable="false" show-icon>
          <template #title>演示账号（口令 Eaw@2026demo）</template>
          <div class="login-page__demo">
            <ElButton link type="primary" @click="fillDemo('admin')">admin 超管</ElButton>
            <ElButton link type="primary" @click="fillDemo('buyer01')">buyer01 采购</ElButton>
            <ElButton link type="primary" @click="fillDemo('sales01')">sales01 销售</ElButton>
            <ElButton link type="primary" @click="fillDemo('wh01')">wh01 仓管</ElButton>
          </div>
        </ElAlert>
      </div>
    </div>
  </div>
</template>

<style lang="less" scoped>
.login-page {
  display: flex;
  height: 100vh;
  background: var(--el-bg-color);

  &__brand {
    flex: 1;
    display: none;
    position: relative;
    padding: 64px;
    color: #fff;
    background:
      radial-gradient(circle at 20% 20%, rgba(64, 158, 255, 0.35), transparent 55%),
      radial-gradient(circle at 80% 70%, rgba(103, 194, 58, 0.28), transparent 50%), #0f172a;

    @media (min-width: 1024px) {
      display: flex;
      align-items: center;
    }
  }

  &__brand-inner {
    max-width: 460px;

    h1 {
      margin: 0;
      font-size: 34px;
      letter-spacing: 2px;
    }
  }

  &__sub {
    margin: 10px 0 36px;
    font-size: 14px;
    letter-spacing: 3px;
    color: rgba(255, 255, 255, 0.55);
  }

  &__points {
    padding: 0;
    margin: 0 0 32px;
    list-style: none;

    li {
      display: flex;
      align-items: flex-start;
      margin-bottom: 18px;
      font-size: 14px;
      line-height: 1.7;
      color: rgba(255, 255, 255, 0.82);
    }

    b {
      color: #fff;
    }
  }

  &__tags {
    display: flex;
    gap: 8px;
  }

  &__panel {
    display: flex;
    flex: 1;
    align-items: center;
    justify-content: center;
    padding: 24px;
  }

  &__card {
    width: 100%;
    max-width: 380px;

    h2 {
      margin: 0;
      font-size: 24px;
    }
  }

  &__hint {
    margin: 8px 0 28px;
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }

  &__submit {
    width: 100%;
  }

  &__demo {
    margin-top: 6px;
    display: flex;
    flex-wrap: wrap;
    gap: 4px 12px;
  }
}
</style>
