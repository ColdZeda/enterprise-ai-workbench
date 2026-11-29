import { defineStore } from 'pinia'
import { asyncRouterMap, constantRouterMap } from '@/router'
import { flatMultiLevelRoutes } from '@/utils/routerHelper'
import { filterRoutesByMenus } from '@/utils/menuRoute'
import { store } from '../index'
import { cloneDeep } from 'lodash-es'

export interface PermissionState {
  routers: AppRouteRecordRaw[]
  addRouters: AppRouteRecordRaw[]
  isAddRouters: boolean
  menuTabRouters: AppRouteRecordRaw[]
}

export const usePermissionStore = defineStore('permission', {
  state: (): PermissionState => ({
    routers: [],
    addRouters: [],
    isAddRouters: false,
    menuTabRouters: []
  }),
  getters: {
    getRouters(): AppRouteRecordRaw[] {
      return this.routers
    },
    getAddRouters(): AppRouteRecordRaw[] {
      return flatMultiLevelRoutes(cloneDeep(this.addRouters))
    },
    getIsAddRouters(): boolean {
      return this.isAddRouters
    },
    getMenuTabRouters(): AppRouteRecordRaw[] {
      return this.menuTabRouters
    }
  },
  actions: {
    /**
     * 用后端下发的菜单码生成可访问路由。
     * 这里不做"角色 → 路由"的映射：角色是后端的事，前端只认菜单码。
     */
    generateRoutesByMenus(menuCodes: string[]): Promise<unknown> {
      return new Promise<void>((resolve) => {
        const routerMap = filterRoutesByMenus(cloneDeep(asyncRouterMap), menuCodes)

        this.addRouters = routerMap.concat([
          {
            path: '/:path(.*)*',
            redirect: '/404',
            name: '404Page',
            meta: {
              hidden: true,
              breadcrumb: false
            }
          }
        ])
        this.routers = cloneDeep(constantRouterMap).concat(routerMap)
        resolve()
      })
    },
    setIsAddRouters(state: boolean): void {
      this.isAddRouters = state
    },
    setMenuTabRouters(routers: AppRouteRecordRaw[]): void {
      this.menuTabRouters = routers
    },
    resetRouters(): void {
      this.routers = []
      this.addRouters = []
      this.isAddRouters = false
      this.menuTabRouters = []
    }
  },
  // 只持久化菜单用的路由表；addRouters 每次登录/刷新都重建，存了反而会用到过期的
  persist: {
    pick: ['routers', 'menuTabRouters'],
    storage: localStorage
  }
})

export const usePermissionStoreWithOut = () => {
  return usePermissionStore(store)
}
