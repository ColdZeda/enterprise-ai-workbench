/**
 * 按菜单码过滤路由。
 *
 * 后端 `/auth/login`、`/auth/me` 只下发一串扁平的 `menu_codes`（见 `app/core/menus.py`），
 * 不返回整棵路由树——树的形状是前端的事。这里做的是最朴素的一件事：
 * **路由上有 `meta.menu` 就必须持有该码**，父级只要有存活子级就留下。
 *
 * `meta.menus`（数组）表示**任一命中即可**：合伙人页 4 个 tab 各有自己的码，
 * 只拿 `partner:performance` 的人也该进得去这一页（页面内部再按码显隐 tab）。
 */
export const filterRoutesByMenus = (
  routes: AppRouteRecordRaw[],
  menus: string[]
): AppRouteRecordRaw[] => {
  const result: AppRouteRecordRaw[] = []

  for (const route of routes) {
    const meta = route.meta ?? {}
    if (meta.hidden && !meta.canTo) continue

    const need = meta.menu
    const anyOf = meta.menus
    const allowed =
      (!need && !anyOf) ||
      (need ? menus.includes(need) : false) ||
      (anyOf ? anyOf.some((code) => menus.includes(code)) : false)

    if (route.children && route.children.length > 0) {
      const children = filterRoutesByMenus(route.children, menus)
      if (children.length > 0) {
        result.push({ ...route, children })
      }
      continue
    }

    if (allowed) result.push({ ...route })
  }

  return result
}
