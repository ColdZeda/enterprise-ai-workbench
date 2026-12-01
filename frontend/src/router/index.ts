import { createRouter, createWebHashHistory } from 'vue-router'
import type { RouteRecordRaw } from 'vue-router'
import type { App } from 'vue'
import { Layout } from '@/utils/routerHelper'
import { useI18n } from '@/hooks/web/useI18n'
import { NO_RESET_WHITE_LIST } from '@/constants'

const { t } = useI18n()

export const constantRouterMap: AppRouteRecordRaw[] = [
  {
    path: '/',
    component: Layout,
    redirect: '/workbench/todo',
    name: 'Root',
    meta: {
      hidden: true
    }
  },
  {
    path: '/redirect',
    component: Layout,
    name: 'RedirectWrap',
    children: [
      {
        path: '/redirect/:path(.*)',
        name: 'Redirect',
        component: () => import('@/views/Redirect/Redirect.vue'),
        meta: {}
      }
    ],
    meta: {
      hidden: true,
      noTagsView: true
    }
  },
  {
    path: '/login',
    component: () => import('@/views/Login/Login.vue'),
    name: 'Login',
    meta: {
      hidden: true,
      title: t('router.login'),
      noTagsView: true
    }
  },
  {
    path: '/personal',
    component: Layout,
    redirect: '/personal/personal-center',
    name: 'Personal',
    meta: {
      title: t('router.personal'),
      hidden: true,
      canTo: true
    },
    children: [
      {
        path: 'personal-center',
        component: () => import('@/views/Personal/PersonalCenter/PersonalCenter.vue'),
        name: 'PersonalCenter',
        meta: {
          title: t('router.personalCenter'),
          hidden: true,
          canTo: true
        }
      }
    ]
  },
  {
    // 消息中心：**菜单外**（plan §1.3 原话）。消息是"登录用户看自己的"，
    // 不挂菜单码；侧栏不出现，入口是顶栏铃铛的「查看全部」。
    path: '/notice',
    component: Layout,
    redirect: '/notice/index',
    name: 'Notice',
    meta: {
      title: '站内消息',
      hidden: true,
      canTo: true
    },
    children: [
      {
        path: 'index',
        component: () => import('@/views/Notice/Index.vue'),
        name: 'NoticeIndex',
        meta: {
          title: '站内消息',
          icon: 'vi-ant-design:bell-outlined'
        }
      }
    ]
  },
  {
    path: '/404',
    component: () => import('@/views/Error/404.vue'),
    name: 'NoFind',
    meta: {
      hidden: true,
      title: '404',
      noTagsView: true
    }
  }
]

/**
 * 需要登录 + 菜单码才能进的路由。
 * `meta.menu` 与后端 `app/core/menus.py` 的 Menu 常量一一对应，写错就是进不去。
 */
export const asyncRouterMap: AppRouteRecordRaw[] = [
  {
    path: '/workbench',
    component: Layout,
    redirect: '/workbench/todo',
    name: 'Workbench',
    meta: {
      title: '工作台',
      icon: 'vi-ant-design:dashboard-filled',
      alwaysShow: true
    },
    children: [
      {
        path: 'todo',
        component: () => import('@/views/Workbench/Index.vue'),
        name: 'WorkbenchTodo',
        meta: {
          title: '待办',
          icon: 'vi-ant-design:check-square-filled',
          affix: true,
          menu: 'workbench:todo'
        }
      }
    ]
  },
  {
    path: '/purchase',
    component: Layout,
    redirect: '/purchase/requests',
    name: 'Purchase',
    meta: {
      title: '采购',
      icon: 'vi-ant-design:shopping-cart-outlined',
      alwaysShow: true
    },
    children: [
      {
        path: 'requests',
        component: () => import('@/views/Purchase/Requests.vue'),
        name: 'PurchaseRequests',
        meta: {
          title: '采购申请',
          icon: 'vi-ant-design:file-text-outlined',
          menu: 'purchase:request'
        }
      },
      {
        path: 'approve',
        component: () => import('@/views/Purchase/Approve.vue'),
        name: 'PurchaseApprove',
        meta: {
          title: '审批',
          icon: 'vi-ant-design:audit-outlined',
          menu: 'purchase:approve'
        }
      }
    ]
  },
  {
    path: '/inventory',
    component: Layout,
    redirect: '/inventory/stock',
    name: 'Inventory',
    meta: {
      title: '库存',
      icon: 'vi-ant-design:database-outlined',
      alwaysShow: true
    },
    children: [
      {
        path: 'stock',
        component: () => import('@/views/Inventory/Stock.vue'),
        name: 'InventoryStock',
        meta: {
          title: '库存与流水',
          icon: 'vi-ant-design:appstore-outlined',
          menu: 'inv:stock'
        }
      },
      {
        path: 'receipts',
        component: () => import('@/views/Inventory/Receipts.vue'),
        name: 'InventoryReceipts',
        meta: {
          title: '收货',
          icon: 'vi-ant-design:inbox-outlined',
          menu: 'inv:stock'
        }
      },
      {
        path: 'warns',
        component: () => import('@/views/Inventory/Warns.vue'),
        name: 'InventoryWarns',
        meta: {
          title: '库存预警',
          icon: 'vi-ant-design:alert-outlined',
          menu: 'inv:warn'
        }
      }
    ]
  },
  {
    path: '/finance',
    component: Layout,
    redirect: '/finance/payables',
    name: 'Finance',
    meta: {
      title: '财务',
      icon: 'vi-ant-design:account-book-outlined',
      alwaysShow: true
    },
    children: [
      {
        path: 'payables',
        component: () => import('@/views/Finance/Payables.vue'),
        name: 'FinancePayables',
        meta: {
          title: '应付',
          icon: 'vi-ant-design:money-collect-outlined',
          menu: 'fin:payable'
        }
      }
    ]
  },
  {
    path: '/kb',
    component: Layout,
    redirect: '/kb/ask',
    name: 'Kb',
    meta: {
      title: '知识库',
      icon: 'vi-ant-design:read-outlined',
      alwaysShow: true
    },
    children: [
      {
        path: 'ask',
        component: () => import('@/views/Kb/Ask.vue'),
        name: 'KbAsk',
        meta: {
          title: '知识库问答',
          icon: 'vi-ant-design:question-circle-outlined',
          menu: 'kb:ask'
        }
      },
      {
        path: 'documents',
        component: () => import('@/views/Kb/Documents.vue'),
        name: 'KbDocuments',
        meta: {
          title: '文档管理',
          icon: 'vi-ant-design:file-text-outlined',
          menu: 'kb:doc'
        }
      }
    ]
  },
  {
    path: '/crm',
    component: Layout,
    redirect: '/crm/customers',
    name: 'Crm',
    meta: {
      title: '客户管理',
      icon: 'vi-ant-design:team-outlined',
      alwaysShow: true
    },
    children: [
      {
        path: 'customers',
        component: () => import('@/views/Crm/Customers.vue'),
        name: 'CrmCustomers',
        meta: {
          title: '客户列表',
          icon: 'vi-ant-design:contacts-outlined',
          menu: 'crm:customer'
        }
      },
      {
        path: 'public',
        component: () => import('@/views/Crm/PublicPool.vue'),
        name: 'CrmPublic',
        meta: {
          title: '客户公海',
          icon: 'vi-ant-design:cloud-outlined',
          menu: 'crm:public'
        }
      },
      {
        path: 'daily',
        component: () => import('@/views/Crm/Daily.vue'),
        name: 'CrmDaily',
        meta: {
          title: '销售日报',
          icon: 'vi-ant-design:form-outlined',
          menu: 'crm:daily'
        }
      }
    ]
  },
  {
    path: '/sales',
    component: Layout,
    redirect: '/sales/orders',
    name: 'Sales',
    meta: {
      title: '销售',
      icon: 'vi-ant-design:shopping-cart-outlined',
      alwaysShow: true
    },
    children: [
      {
        path: 'orders',
        component: () => import('@/views/Sales/Orders.vue'),
        name: 'SalesOrders',
        meta: {
          title: '销售订单',
          icon: 'vi-ant-design:profile-outlined',
          menu: 'so:order'
        }
      },
      {
        path: 'shipping',
        component: () => import('@/views/Sales/Shipping.vue'),
        name: 'SalesShipping',
        meta: {
          title: '待出库',
          icon: 'vi-ant-design:export-outlined',
          menu: 'so:ship'
        }
      }
    ]
  },
  {
    path: '/prod',
    component: Layout,
    redirect: '/prod/work-orders',
    name: 'Prod',
    meta: {
      title: '生产',
      icon: 'vi-ant-design:tool-outlined',
      alwaysShow: true
    },
    children: [
      {
        path: 'work-orders',
        component: () => import('@/views/Prod/WorkOrders.vue'),
        name: 'ProdWorkOrders',
        meta: {
          title: '生产工单',
          icon: 'vi-ant-design:build-outlined',
          menu: 'prod:workorder'
        }
      }
    ]
  },
  {
    path: '/partner',
    component: Layout,
    redirect: '/partner/index',
    name: 'Partner',
    meta: {
      title: '合伙人',
      icon: 'vi-ant-design:usergroup-add-outlined',
      alwaysShow: true
    },
    children: [
      {
        path: 'index',
        component: () => import('@/views/Partner/Index.vue'),
        name: 'PartnerIndex',
        meta: {
          title: '合伙人',
          icon: 'vi-ant-design:usergroup-add-outlined',
          // 4 个 tab 各有自己的码，任一命中就能进这一页；页内再逐个显隐 tab
          menus: ['partner:config', 'partner:rule', 'partner:performance', 'partner:settle']
        }
      }
    ]
  },
  {
    path: '/agent',
    component: Layout,
    redirect: '/agent/tasks',
    name: 'Agent',
    meta: {
      title: '智能体',
      icon: 'vi-carbon:machine-learning-model',
      alwaysShow: true
    },
    children: [
      {
        path: 'tasks',
        component: () => import('@/views/Agent/Tasks.vue'),
        name: 'AgentTasks',
        meta: {
          title: '智能体任务',
          icon: 'vi-ant-design:robot-outlined',
          menu: 'agent:task'
        }
      },
      {
        path: 'simple',
        component: () => import('@/views/Agent/Simple.vue'),
        name: 'AgentSimple',
        meta: {
          title: '简易智能体',
          icon: 'vi-ant-design:thunderbolt-outlined',
          menu: 'agent:build'
        }
      },
      {
        path: 'advanced',
        component: () => import('@/views/Agent/Advanced.vue'),
        name: 'AgentAdvanced',
        meta: {
          title: '高级智能体',
          icon: 'vi-ant-design:deployment-unit-outlined',
          menu: 'agent:build'
        }
      },
      {
        path: 'records',
        component: () => import('@/views/Agent/Records.vue'),
        name: 'AgentRecords',
        meta: {
          title: '执行记录',
          icon: 'vi-ant-design:history-outlined',
          menu: 'agent:record'
        }
      }
    ]
  },
  {
    path: '/ai',
    component: Layout,
    redirect: '/ai/drafts',
    name: 'Ai',
    meta: {
      title: 'AI 助手',
      icon: 'vi-carbon:machine-learning-model',
      alwaysShow: true
    },
    children: [
      {
        path: 'drafts',
        component: () => import('@/views/Ai/Drafts.vue'),
        name: 'AiDrafts',
        meta: {
          title: '待审草稿箱',
          icon: 'vi-ant-design:file-done-outlined',
          menu: 'purchase:request'
        }
      },
      {
        path: 'actions',
        component: () => import('@/views/Ai/Actions.vue'),
        name: 'AiActions',
        meta: {
          title: 'AI 动作记录',
          icon: 'vi-ant-design:history-outlined',
          menu: 'workbench:todo'
        }
      }
    ]
  },
  // 组织管理是**业务层**的东西（人 / 部门 / 角色），不是"系统设置"，所以单开一个顶级分组（D-038）。
  // 菜单码仍沿用 `system:user|dept|role`：改码名要迁移角色里存的 JSON，而页面显示的是中文名，没有收益。
  {
    path: '/org',
    component: Layout,
    redirect: '/org/users',
    name: 'Org',
    meta: {
      title: '组织管理',
      icon: 'vi-ant-design:team-outlined',
      alwaysShow: true
    },
    children: [
      {
        path: 'users',
        component: () => import('@/views/Org/Users.vue'),
        name: 'OrgUsers',
        meta: {
          title: '员工管理',
          icon: 'vi-ant-design:user-outlined',
          menu: 'system:user'
        }
      },
      {
        path: 'depts',
        component: () => import('@/views/Org/Depts.vue'),
        name: 'OrgDepts',
        meta: {
          title: '部门管理',
          icon: 'vi-ant-design:apartment-outlined',
          menu: 'system:dept'
        }
      },
      {
        path: 'roles',
        component: () => import('@/views/Org/Roles.vue'),
        name: 'OrgRoles',
        meta: {
          title: '角色管理',
          icon: 'vi-ant-design:safety-certificate-outlined',
          menu: 'system:role'
        }
      }
    ]
  },
  {
    path: '/settings',
    component: Layout,
    redirect: '/settings/configs',
    name: 'Settings',
    meta: {
      title: '设置',
      icon: 'vi-ant-design:setting-outlined',
      alwaysShow: true
    },
    children: [
      {
        path: 'configs',
        component: () => import('@/views/Settings/Configs.vue'),
        name: 'SettingsConfigs',
        meta: {
          title: '参数配置',
          icon: 'vi-ant-design:control-outlined',
          menu: 'system:config'
        }
      },
      {
        path: 'logs',
        component: () => import('@/views/Settings/Logs.vue'),
        name: 'SettingsLogs',
        meta: {
          title: '操作日志',
          icon: 'vi-ant-design:profile-outlined',
          menu: 'system:log'
        }
      }
    ]
  }
]

const router = createRouter({
  history: createWebHashHistory(),
  strict: true,
  routes: constantRouterMap as RouteRecordRaw[],
  scrollBehavior: () => ({ left: 0, top: 0 })
})

export const resetRouter = (): void => {
  router.getRoutes().forEach((route) => {
    const { name } = route
    if (name && !NO_RESET_WHITE_LIST.includes(name as string)) {
      router.hasRoute(name) && router.removeRoute(name)
    }
  })
}

export const setupRouter = (app: App<Element>) => {
  app.use(router)
}

export default router
