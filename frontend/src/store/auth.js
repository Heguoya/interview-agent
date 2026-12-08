// 登录态：模块级 reactive 单例 + localStorage 持久化。
// 与后端 api/deps.py 的 get_current_user 对齐：token 通过
// Authorization: Bearer <token> 传递；DEV_MODE 下 wx-login 接受任意 code。
import { reactive } from 'vue'

const STORAGE_KEY = 'interview_auth_token'

export const authState = reactive({
  token: localStorage.getItem(STORAGE_KEY) || '',
})

export function setToken(token) {
  authState.token = token || ''
  if (authState.token) {
    localStorage.setItem(STORAGE_KEY, authState.token)
  } else {
    localStorage.removeItem(STORAGE_KEY)
  }
}

export function isLoggedIn() {
  return !!authState.token
}

// 走 /api/auth/wx-login。DEV_MODE 下后端允许任意 code，生产由微信回调换取。
export async function login() {
  try {
    const resp = await fetch('/api/auth/wx-login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code: 'web_login_' + Date.now() }),
    })
    const data = await resp.json()
    if (data && data.token) {
      setToken(data.token)
      return true
    }
    return false
  } catch (e) {
    console.error('login failed:', e)
    return false
  }
}

export function logout() {
  if (authState.token) {
    // 尽力通知后端失效会话（失败不影响本地清理）
    fetch(`/api/auth/logout?token=${encodeURIComponent(authState.token)}`).catch(() => {})
  }
  setToken('')
}
