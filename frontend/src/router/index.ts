import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'

import { useAuthStore } from '@/stores/auth'

declare module 'vue-router' {
  interface RouteMeta {
    public?: boolean
    title?: string
    permission?: string
  }
}

const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    name: 'login',
    component: () => import('@/views/LoginView.vue'),
    meta: { public: true, title: '登录' },
  },
  {
    path: '/',
    component: () => import('@/layouts/AppLayout.vue'),
    children: [
      {
        path: '',
        name: 'dashboard',
        component: () => import('@/views/DashboardView.vue'),
        meta: { title: '仪表盘' },
      },
      {
        path: 'parts',
        name: 'parts',
        component: () => import('@/views/PartsListView.vue'),
        meta: { title: '物料' },
      },
      {
        path: 'ai-search',
        name: 'ai-search',
        component: () => import('@/views/AiSearchView.vue'),
        meta: { title: 'AI 搜索' },
      },
      {
        path: 'compare',
        name: 'compare',
        component: () => import('@/views/CompareView.vue'),
        meta: { title: '器件比较' },
      },
      {
        path: 'parts/new',
        name: 'part-new',
        component: () => import('@/views/PartFormView.vue'),
        meta: { title: '新建物料', permission: 'material.edit' },
      },
      {
        path: 'parts/bulk-edit',
        name: 'parts-bulk-edit',
        component: () => import('@/views/BulkEditView.vue'),
        meta: { title: '批量编辑', permission: 'material.edit' },
      },
      {
        path: 'parts/:id',
        name: 'part-detail',
        component: () => import('@/views/PartDetailView.vue'),
        meta: { title: '物料详情' },
      },
      {
        path: 'parts/:id/edit',
        name: 'part-edit',
        component: () => import('@/views/PartFormView.vue'),
        meta: { title: '编辑物料', permission: 'material.edit' },
      },
      {
        path: 'categories',
        name: 'categories',
        component: () => import('@/views/CategoriesView.vue'),
        meta: { title: '分类' },
      },
      {
        path: 'directory',
        name: 'directory',
        component: () => import('@/views/DirectoryView.vue'),
        meta: { title: '制造商与供应商' },
      },
      {
        path: 'locations',
        name: 'locations',
        component: () => import('@/views/LocationsView.vue'),
        meta: { title: '库位' },
      },
      {
        path: 'inventory',
        name: 'inventory',
        component: () => import('@/views/InventoryView.vue'),
        meta: { title: '库存' },
      },
      {
        path: 'projects',
        name: 'projects',
        component: () => import('@/views/ProjectsView.vue'),
        meta: { title: '项目' },
      },
      {
        path: 'projects/:id',
        name: 'project-detail',
        component: () => import('@/views/ProjectDetailView.vue'),
        meta: { title: '项目详情' },
      },
      {
        path: 'boms',
        name: 'boms',
        component: () => import('@/views/BomListView.vue'),
        meta: { title: 'BOM 列表' },
      },
      {
        path: 'bom-plans',
        name: 'bom-plans',
        component: () => import('@/views/BomPlanView.vue'),
        meta: { title: '备料分析' },
      },
      {
        path: 'boms/:id',
        name: 'bom-detail',
        component: () => import('@/views/BomDetailView.vue'),
        meta: { title: 'BOM' },
      },
      {
        path: 'purchase',
        name: 'purchase',
        component: () => import('@/views/PurchaseView.vue'),
        meta: { title: '采购' },
      },
      {
        path: 'purchase/orders/:id',
        name: 'purchase-order-detail',
        component: () => import('@/views/PurchaseOrderDetailView.vue'),
        meta: { title: '采购订单' },
      },
      {
        path: 'imports',
        name: 'imports',
        component: () => import('@/views/ImportsView.vue'),
        meta: { title: '导入' },
      },
      {
        path: 'tokens',
        name: 'tokens',
        component: () => import('@/views/ApiTokensView.vue'),
        meta: { title: 'API 令牌' },
      },
      {
        path: 'system',
        name: 'system',
        component: () => import('@/views/SystemView.vue'),
        meta: { title: '系统管理', permission: 'system.admin' },
      },
      {
        path: 'forbidden',
        name: 'forbidden',
        component: () => import('@/views/ForbiddenView.vue'),
        meta: { title: '无权限' },
      },
    ],
  },
  {
    path: '/:pathMatch(.*)*',
    name: 'not-found',
    component: () => import('@/views/NotFoundView.vue'),
    meta: { title: '页面不存在' },
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior: () => ({ top: 0 }),
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  if (!auth.initialized) await auth.bootstrap()

  if (to.meta.public) {
    if (to.name === 'login' && auth.isAuthenticated) {
      const redirect = typeof to.query.redirect === 'string' ? to.query.redirect : ''
      return redirect.startsWith('/') && !redirect.startsWith('//') ? redirect : { name: 'dashboard' }
    }
    return true
  }

  if (!auth.isAuthenticated) {
    return {
      name: 'login',
      query: to.fullPath && to.fullPath !== '/' ? { redirect: to.fullPath } : undefined,
    }
  }

  if (to.meta.permission && !auth.hasPermission(to.meta.permission)) {
    return { name: 'forbidden' }
  }
  return true
})

router.afterEach((to) => {
  document.title = to.meta.title ? `${to.meta.title} · PartStow` : 'PartStow'
})

export default router
