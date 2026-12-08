// axios 实例：统一 baseURL + 自动注入 Bearer token + 401 清理。
// 用于会员中心等需要鉴权的接口；面试页仍用裸 fetch（DEV_MODE 下免登录）。
import axios from 'axios'
import { authState, setToken } from '../store/auth'

const api = axios.create({
  baseURL: '/api',
  headers: { 'Content-Type': 'application/json' },
})

api.interceptors.request.use((config) => {
  if (authState.token) {
    config.headers = config.headers || {}
    config.headers.Authorization = `Bearer ${authState.token}`
  }
  return config
})

api.interceptors.response.use(
  (res) => res,
  (err) => {
    if (err.response && err.response.status === 401) {
      // token 失效：清理本地态，下次操作会引导重新登录
      setToken('')
    }
    return Promise.reject(err)
  },
)

export default api
