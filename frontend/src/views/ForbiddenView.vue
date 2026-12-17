<script setup lang="ts">
import { NButton } from 'naive-ui'
import { useRouter } from 'vue-router'

import PageHeader from '@/components/PageHeader.vue'

const router = useRouter()
</script>

<template>
  <div>
    <PageHeader title="无权限" subtitle="当前账号没有访问该页面的权限。" />
    <div class="ps-card">
      <p>如有需要，请联系系统管理员调整角色，或返回有权限的页面。</p>
      <div class="ps-actions" style="margin-top: 14px">
        <NButton type="primary" @click="router.push('/')">返回仪表盘</NButton>
        <NButton @click="router.push('/parts')">查看物料</NButton>
      </div>
    </div>
  </div>
</template>
