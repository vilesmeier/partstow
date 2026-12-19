<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import {
  NDrawer,
  NDrawerContent,
  NDropdown,
  NMenu,
  useMessage,
  type MenuOption,
} from 'naive-ui'
import { RouterView, useRoute, useRouter } from 'vue-router'

import GlobalSearch from '@/components/GlobalSearch.vue'
import PasswordDialog from '@/components/PasswordDialog.vue'
import { useAuthStore } from '@/stores/auth'
import { useMetaStore } from '@/stores/meta'
import { apiErrorMessage } from '@/utils/errors'
import { roleLabel } from '@/utils/format'

const route = useRoute()
const router = useRouter()
const message = useMessage()
const auth = useAuthStore()
const meta = useMetaStore()

const drawerOpen = ref(false)
const passwordDialogOpen = ref(false)

const NAV_ITEMS = [
  { key: 'dashboard', label: '仪表盘', path: '/' },
  { key: 'parts', label: '物料', path: '/parts' },
  { key: 'ai-search', label: 'AI 搜索', path: '/ai-search' },
  { key: 'compare', label: '器件比较', path: '/compare' },
  { key: 'categories', label: '分类', path: '/categories' },
  { key: 'directory', label: '制造商与供应商', path: '/directory' },
  { key: 'locations', label: '库位', path: '/locations' },
  { key: 'inventory', label: '库存', path: '/inventory' },
  { key: 'projects', label: '项目', path: '/projects' },
  { key: 'boms', label: 'BOM', path: '/boms' },
  { key: 'bom-plans', label: '备料分析', path: '/bom-plans' },
  { key: 'purchase', label: '采购', path: '/purchase' },
  { key: 'imports', label: '导入', path: '/imports' },
  { key: 'tokens', label: 'API 令牌', path: '/tokens' },
  { key: 'system', label: '系统管理', path: '/system', permission: 'system.admin' },
] as const

const navItems = computed(() =>
  NAV_ITEMS.filter((item) => {
    if ('permission' in item && item.permission) return auth.hasPermission(item.permission)
    return true
  }),
)

const menuOptions = computed<MenuOption[]>(() =>
  navItems.value.map((item) => ({ key: item.key, label: item.label })),
)

const activeKey = computed(() => {
  const name = String(route.name ?? '')
  if (name === 'part-detail' || name === 'part-new' || name === 'part-edit' || name === 'parts-bulk-edit') {
    return 'parts'
  }
  if (name === 'project-detail') return 'projects'
  if (name === 'bom-detail' || name === 'boms') return 'boms'
  if (name === 'purchase-order-detail') return 'purchase'
  const item = navItems.value.find((entry) => entry.path === route.path)
  return item?.key ?? (name === 'dashboard' ? 'dashboard' : name)
})

function onMenuSelect(key: string): void {
  const item = navItems.value.find((entry) => entry.key === key)
  if (item) {
    drawerOpen.value = false
    if (route.path !== item.path) void router.push(item.path)
  }
}

const userMenuOptions = computed<MenuOption[]>(() => {
  const options: MenuOption[] = []
  if (auth.user?.has_password) options.push({ label: '修改密码', key: 'password' })
  options.push({ label: '退出登录', key: 'logout' })
  return options
})

const displayName = computed(() => auth.user?.display_name || auth.user?.username || '')
const roleText = computed(() => {
  const roles = auth.user?.roles ?? []
  return roles.length ? roleLabel(roles[0] as string) : ''
})
const avatarInitial = computed(() => (displayName.value || '?').slice(0, 1).toUpperCase())

async function onUserAction(key: string): Promise<void> {
  if (key === 'password') {
    passwordDialogOpen.value = true
    return
  }
  if (key === 'logout') {
    let logoutUrl: string | null = null
    try {
      logoutUrl = await auth.logout()
    } catch (err) {
      message.warning(apiErrorMessage(err))
    }
    if (logoutUrl) {
      window.location.href = logoutUrl
    } else {
      await router.replace({ name: 'login' })
    }
  }
}

watch(
  () => route.fullPath,
  () => {
    drawerOpen.value = false
  },
)

onMounted(() => {
  void meta.ensureLoaded()
})
</script>

<template>
  <div class="ps-shell">
    <aside class="ps-sidebar">
      <div class="ps-brand">
        <span class="ps-brand-mark">PS</span>
        <span>PartStow</span>
      </div>
      <nav class="ps-sidebar-nav" aria-label="主导航">
        <NMenu
          :options="menuOptions"
          :value="activeKey"
          :indent="16"
          @update:value="(key: string | number) => onMenuSelect(String(key))"
        />
      </nav>
      <div class="ps-sidebar-footer">
        <div>物料与库存管理</div>
        <div v-if="meta.version">v{{ meta.version }}</div>
      </div>
    </aside>

    <div class="ps-main">
      <header class="ps-topbar">
        <button
          type="button"
          class="ps-menu-btn"
          aria-label="打开导航"
          @click="drawerOpen = true"
        >
          ☰
        </button>
        <span class="ps-topbar-brand">PartStow</span>
        <GlobalSearch />
        <div class="ps-topbar-spacer" />
        <NDropdown
          trigger="click"
          placement="bottom-end"
          :options="userMenuOptions"
          @select="onUserAction"
        >
          <button type="button" class="ps-user-block" aria-label="用户菜单">
            <span class="ps-avatar">{{ avatarInitial }}</span>
            <span class="ps-user-name">{{ displayName }}</span>
            <span class="ps-muted ps-mobile-hide">{{ roleText }}</span>
          </button>
        </NDropdown>
      </header>

      <main class="ps-content">
        <RouterView />
      </main>
    </div>

    <NDrawer v-model:show="drawerOpen" :width="248" placement="left">
      <NDrawerContent title="PartStow" closable>
        <div class="ps-drawer-nav">
          <NMenu
            :options="menuOptions"
            :value="activeKey"
            :indent="16"
            @update:value="(key: string | number) => onMenuSelect(String(key))"
          />
        </div>
        <template #footer>
          <span class="ps-muted">{{ displayName }} · {{ roleText }}</span>
        </template>
      </NDrawerContent>
    </NDrawer>

    <PasswordDialog v-model:show="passwordDialogOpen" />
  </div>
</template>
