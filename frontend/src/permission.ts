import router from './router'
import type { RouteRecordRaw } from 'vue-router'
import { useTitle } from '@/hooks/web/useTitle'
import { useNProgress } from '@/hooks/web/useNProgress'
import { usePermissionStoreWithOut } from '@/store/modules/permission'
import { usePageLoading } from '@/hooks/web/usePageLoading'
import { NO_REDIRECT_WHITE_LIST } from '@/constants'
import { useUserStoreWithOut } from '@/store/modules/user'

const { start, done } = useNProgress()

const { loadStart, loadDone } = usePageLoading()

/**
 * 本次页面加载里是否已经跟后端确认过身份。
 * 只在内存里——刷新页面就重置，于是 F5 后会用 httpOnly cookie 静默复原一次。
 */
let identityVerified = false

router.beforeEach(async (to, _from, next) => {
  start()
  loadStart()
  const permissionStore = usePermissionStoreWithOut()
  const userStore = useUserStoreWithOut()

  if (!userStore.getUserInfo) {
    if (NO_REDIRECT_WHITE_LIST.indexOf(to.path) !== -1) {
      next()
    } else {
      next(`/login?redirect=${to.path}`)
    }
    return
  }

  if (to.path === '/login') {
    next({ path: '/' })
    return
  }

  // 本地有身份但还没跟后端核对过：cookie 可能已经过期或被撤销
  if (!identityVerified) {
    try {
      await userStore.fetchIdentity()
      identityVerified = true
    } catch {
      // 401 已在 axios 拦截器里清空本地状态，这里只负责把用户送回登录页
      next(`/login?redirect=${to.path}`)
      return
    }
    // 身份可能变了（换了人 / 权限调整过），路由表重建一次
    permissionStore.setIsAddRouters(false)
  }

  if (permissionStore.getIsAddRouters) {
    next()
    return
  }

  await permissionStore.generateRoutesByMenus(userStore.getMenuCodes)
  permissionStore.getAddRouters.forEach((route) => {
    router.addRoute(route as unknown as RouteRecordRaw)
  })
  permissionStore.setIsAddRouters(true)

  if (to.path === '/') {
    // 落地页取决于这个人有哪些菜单，不能写死
    const first = permissionStore.getAddRouters[0]?.path
    next({ path: first ?? '/404', replace: true })
    return
  }

  next({ ...to, replace: true })
})

router.afterEach((to) => {
  useTitle(to?.meta?.title as string)
  done()
  loadDone()
})
