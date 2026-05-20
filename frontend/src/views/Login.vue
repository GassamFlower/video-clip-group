<template>
  <div class="auth-page">
    <div class="auth-card">
      <div class="auth-header">
        <h1>{{ isRegister ? '注册账号' : '登录' }}</h1>
        <p class="auth-sub">VideoClipGroup · 视频批量混剪平台</p>
      </div>

      <el-form
        :model="form"
        :rules="rules"
        ref="formRef"
        @submit.prevent="submit"
        label-position="top"
        size="large"
      >
        <el-form-item label="邮箱" prop="email">
          <el-input v-model="form.email" placeholder="your@email.com" />
        </el-form-item>

        <el-form-item label="密码" prop="password">
          <el-input v-model="form.password" type="password" show-password placeholder="至少 6 位" />
        </el-form-item>

        <el-form-item v-if="isRegister" label="确认密码" prop="confirmPassword">
          <el-input v-model="form.confirmPassword" type="password" show-password placeholder="再次输入密码" />
        </el-form-item>

        <el-form-item v-if="isRegister" label="昵称（选填）" prop="nickname">
          <el-input v-model="form.nickname" placeholder="你的显示名称" />
        </el-form-item>

        <el-alert
          v-if="errorMsg"
          :title="errorMsg"
          type="error"
          show-icon
          :closable="true"
          @close="errorMsg = ''"
          style="margin-bottom: 16px"
        />

        <el-button type="primary" native-type="submit" :loading="loading" style="width: 100%">
          {{ isRegister ? '注册' : '登录' }}
        </el-button>
      </el-form>

      <div class="auth-footer">
        <span v-if="isRegister">已有账号？</span>
        <span v-else>还没有账号？</span>
        <el-button type="primary" link @click="toggleMode">
          {{ isRegister ? '去登录' : '注册新账号' }}
        </el-button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { reactive, ref, computed } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import type { FormInstance, FormRules } from 'element-plus'
import { saveAuth } from '@/stores/auth'

const router = useRouter()
const route = useRoute()
const formRef = ref<FormInstance>()
const loading = ref(false)
const errorMsg = ref('')

// 通过 URL 参数控制登录/注册模式
const isRegister = computed(() => route.query.mode === 'register')

const form = reactive({
  email: '',
  password: '',
  confirmPassword: '',
  nickname: '',
})

const rules: FormRules = {
  email: [
    { required: true, message: '请输入邮箱', trigger: 'blur' },
    { type: 'email', message: '请输入有效的邮箱地址', trigger: 'blur' },
  ],
  password: [
    { required: true, message: '请输入密码', trigger: 'blur' },
    { min: 6, message: '密码至少 6 位', trigger: 'blur' },
  ],
  confirmPassword: [
    {
      validator: (_rule: any, value: string, callback: Function) => {
        if (isRegister.value && value !== form.password) {
          callback(new Error('两次输入的密码不一致'))
        } else {
          callback()
        }
      },
      trigger: 'blur',
    },
  ],
}

function toggleMode() {
  errorMsg.value = ''
  form.password = ''
  form.confirmPassword = ''
  router.push(isRegister.value ? '/login' : '/login?mode=register')
}

async function submit() {
  if (!formRef.value) return
  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return

  loading.value = true
  errorMsg.value = ''

  try {
    if (isRegister.value) {
      const resp = await fetch('/api/auth/register', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          email: form.email,
          password: form.password,
          nickname: form.nickname,
        }),
      })
      const data = await resp.json()
      if (!resp.ok) { errorMsg.value = data.detail || '注册失败'; return }
      // 注册成功后自动跳转到登录页
      router.push('/login')
      ElMessage.success('注册成功，请登录')
    } else {
      const resp = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: form.email, password: form.password }),
      })
      const data = await resp.json()
      if (!resp.ok) { errorMsg.value = data.detail || '登录失败'; return }

      saveAuth(data.token, data.user)
      ElMessage.success('登录成功')
      // 跳转到之前访问的页面或首页
      const redirect = (route.query.redirect as string) || '/'
      router.push(redirect)
    }
  } catch (err: any) {
    errorMsg.value = '网络错误，请检查服务是否运行'
  }
  loading.value = false
}
</script>

<style scoped>
.auth-page {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 100vh;
  background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
  padding: 20px;
}
.auth-card {
  background: #fff;
  border-radius: 16px;
  padding: 40px;
  width: 420px;
  max-width: 100%;
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.15);
}
.auth-header {
  text-align: center;
  margin-bottom: 32px;
}
.auth-header h1 {
  font-size: 24px;
  font-weight: 700;
  color: #1e293b;
  margin-bottom: 6px;
}
.auth-sub {
  font-size: 13px;
  color: #94a3b8;
}
.auth-footer {
  text-align: center;
  margin-top: 20px;
  font-size: 14px;
  color: #64748b;
}
</style>
