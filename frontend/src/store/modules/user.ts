import { defineStore } from 'pinia'
import { store } from '../index'
import { ElMessageBox } from 'element-plus'
import { useI18n } from '@/hooks/web/useI18n'
import { loginApi, logoutApi, getMeApi, type LoginParams, type UserProfile } from '@/api/auth'
import { useTagsViewStore } from './tagsView'
import router from '@/router'

interface UserState {
  /** 当前用户；判定"是否已登录"就看它 */
  userInfo?: UserProfile
  /** 后端下发的菜单码：既是菜单可见性，也是路由准入条件 */
  menuCodes: string[]
  /** 数据范围：0=本人 1=本部门 2=全部（与后端 scope.py 一致） */
  dataScope: number
  rememberMe: boolean
  /** 只记账号，口令永不落本地 */
  loginInfo?: { username: string }
}

export const useUserStore = defineStore('user', {
  state: (): UserState => ({
    userInfo: undefined,
    menuCodes: [],
    dataScope: -1,
    rememberMe: true,
    loginInfo: undefined
  }),
  getters: {
    getUserInfo(): UserProfile | undefined {
      return this.userInfo
    },
    getMenuCodes(): string[] {
      return this.menuCodes
    },
    getDataScope(): number {
      return this.dataScope
    },
    getRememberMe(): boolean {
      return this.rememberMe
    },
    getLoginInfo(): { username: string } | undefined {
      return this.loginInfo
    },
    isSuper(): boolean {
      return this.userInfo?.is_super ?? false
    }
  },
  actions: {
    setIdentity(identity: { user: UserProfile; menu_codes: string[]; data_scope: number }) {
      this.userInfo = identity.user
      this.menuCodes = identity.menu_codes ?? []
      this.dataScope = identity.data_scope
    },
    /** 单个菜单码判定；页面和按钮都用它，不去猜角色名 */
    hasMenu(code: string): boolean {
      return this.menuCodes.includes(code)
    },
    async login(params: LoginParams) {
      const res = await loginApi(params)
      this.setIdentity(res.data)
      return res.data
    },
    /** 刷新页面后靠 /auth/me 复原身份：cookie 还有效就无感续上 */
    async fetchIdentity() {
      const res = await getMeApi()
      this.setIdentity(res.data)
      return res.data
    },
    logoutConfirm() {
      const { t } = useI18n()
      ElMessageBox.confirm(t('common.loginOutMessage'), t('common.reminder'), {
        confirmButtonText: t('common.ok'),
        cancelButtonText: t('common.cancel'),
        type: 'warning'
      })
        .then(async () => {
          await this.logout()
        })
        .catch(() => {})
    },
    /** 主动退出：先告知后端撤销会话，失败也要清本地 */
    async logout() {
      try {
        await logoutApi()
      } catch {
        // 会话已失效时退出接口本身就会 401，忽略即可
      }
      this.reset()
    },
    reset() {
      const tagsViewStore = useTagsViewStore()
      tagsViewStore.delAllViews()
      this.userInfo = undefined
      this.menuCodes = []
      this.dataScope = -1
      router.replace('/login')
    },
    setRememberMe(rememberMe: boolean) {
      this.rememberMe = rememberMe
    },
    setLoginInfo(loginInfo: { username: string } | undefined) {
      this.loginInfo = loginInfo
    }
  },
  persist: true
})

export const useUserStoreWithOut = () => {
  return useUserStore(store)
}
