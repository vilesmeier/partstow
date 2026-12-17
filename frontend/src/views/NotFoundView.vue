<script setup lang="ts">
import { NButton } from 'naive-ui'
import { useRouter } from 'vue-router'

const router = useRouter()
</script>

<template>
  <div class="ps-login-page">
    <div class="ps-login-card">
      <div class="ps-login-brand">
        <span class="ps-brand-mark">PS</span>
        <span class="ps-login-title">页面不存在</span>
      </div>
      <p class="ps-login-subtitle">你访问的地址没有对应的页面。</p>
      <NButton type="primary" block @click="router.push('/')">返回仪表盘</NButton>
    </div>
  </div>
</template>
