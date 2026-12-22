<script setup>
import { ref, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import http from '../api'
import { useAuthStore } from '../stores/auth'
import { homeForRole } from '../router/roleHome'

const call = (action, data) => http.post('/auth/console/' + action, data)
const route = useRoute()
const router = useRouter()
const failed = ref(false)
const auth = useAuthStore()

onMounted(async () => {
  const { code, state, error } = route.query
  try {
    if (!location.search) {
      const { url } = await call('start', {})
      location.replace(url)
      return
    }
    // 清除地址栏中的临时授权码。业务令牌只从本系统的 POST 响应获取。
    history.replaceState(history.state, '', location.pathname)
    if (error || typeof code !== 'string' || typeof state !== 'string') throw new Error()
    const result = await call('callback', { code, state })
    if (!result?.access_token) throw new Error()
    auth.acceptLogin(result)
    location.replace(router.resolve(homeForRole(result.user.role)).href)
  } catch {
    failed.value = true
  }
})
</script>

<template>
  <main class="console-login">
    <template v-if="failed">
      <h2>控制台登录未完成</h2>
      <p>请确认已绑定账号且有访问权限，或使用原有方式登录。</p>
      <router-link to="/login">返回原站登录</router-link>
    </template>
    <p v-else>正在核验工作台身份…</p>
  </main>
</template>

<style scoped>
.console-login { margin: 15vh auto; max-width: 30rem; padding: 24px; text-align: center; line-height: 1.8; }
.console-login a { color: #245bc4; }
</style>
