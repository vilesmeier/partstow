<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { NButton, NInput, NModal, useMessage } from 'naive-ui'

import ErrorAlert from '@/components/ErrorAlert.vue'
import { useAuthStore } from '@/stores/auth'

const props = defineProps<{ show: boolean }>()
const emit = defineEmits<{ (event: 'update:show', value: boolean): void }>()

const auth = useAuthStore()
const message = useMessage()

const form = reactive({
  current_password: '',
  new_password: '',
  confirm_password: '',
})
const submitting = ref(false)
const error = ref<unknown>(null)

const visible = computed({
  get: () => props.show,
  set: (value: boolean) => emit('update:show', value),
})

watch(
  () => props.show,
  (show) => {
    if (show) {
      form.current_password = ''
      form.new_password = ''
      form.confirm_password = ''
      error.value = null
    }
  },
)

async function submit(): Promise<void> {
  error.value = null
  if (!form.current_password) {
    message.warning('请输入当前密码')
    return
  }
  if (form.new_password.length < 12) {
    message.warning('新密码至少需要 12 位')
    return
  }
  if (form.new_password !== form.confirm_password) {
    message.warning('两次输入的新密码不一致')
    return
  }
  if (auth.user && form.new_password.toLowerCase() === auth.user.username.toLowerCase()) {
    message.warning('新密码不能与用户名相同')
    return
  }
  submitting.value = true
  try {
    await auth.changePassword({
      current_password: form.current_password,
      new_password: form.new_password,
    })
    message.success('密码已修改')
    visible.value = false
  } catch (err) {
    error.value = err
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <NModal
    v-model:show="visible"
    preset="card"
    title="修改密码"
    :style="{ width: 'min(440px, calc(100vw - 24px))' }"
  >
    <div class="ps-stack" style="gap: 12px">
      <ErrorAlert :error="error" title="修改密码失败" />
      <div class="ps-field">
        <label class="ps-field-label" for="pw-current">当前密码</label>
        <NInput
          :input-props="{ id: 'pw-current' }"
          v-model:value="form.current_password"
          type="password"
          show-password-on="click"
          placeholder="请输入当前密码"
          autocomplete="current-password"
        />
      </div>
      <div class="ps-field">
        <label class="ps-field-label" for="pw-new">新密码（至少 12 位）</label>
        <NInput
          :input-props="{ id: 'pw-new' }"
          v-model:value="form.new_password"
          type="password"
          show-password-on="click"
          placeholder="至少 12 位，且不能与用户名相同"
          autocomplete="new-password"
        />
      </div>
      <div class="ps-field">
        <label class="ps-field-label" for="pw-confirm">确认新密码</label>
        <NInput
          :input-props="{ id: 'pw-confirm' }"
          v-model:value="form.confirm_password"
          type="password"
          show-password-on="click"
          placeholder="再次输入新密码"
          autocomplete="new-password"
          @keyup.enter="submit"
        />
      </div>
      <div class="ps-actions" style="justify-content: flex-end">
        <NButton @click="visible = false">取消</NButton>
        <NButton type="primary" :loading="submitting" @click="submit">保存</NButton>
      </div>
    </div>
  </NModal>
</template>
