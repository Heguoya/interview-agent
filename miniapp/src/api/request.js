/**
 * HTTP request wrapper for uni-app multi-platform.
 * Works on: WeChat Mini-Program, H5, App.
 */
// 默认连本机后端。
// ⚠️ 微信开发者工具模拟器的 127.0.0.1 是「模拟器自己的回环」，连不到宿主机后端，
// 会导致请求 timeout。所以默认用宿主机的局域网 IP（192.168.1.21）。
// 若本机 IP 变化，可选：① 改下面默认值；② 构建变量 VITE_API_BASE；③ 运行时在首页点「修改地址」。
const DEFAULT_BASE_URL = import.meta.env.VITE_API_BASE || 'http://192.168.1.21:8000'

// 运行时可覆盖：优先用本地存储里用户设置过的地址（无需重新构建即可切换）。
function getBaseUrl() {
  return uni.getStorageSync('API_BASE_URL') || DEFAULT_BASE_URL
}
function setBaseUrl(url) {
  const v = (url || '').trim().replace(/\/+$/, '')
  if (v) uni.setStorageSync('API_BASE_URL', v)
  return v
}

function getToken() {
  return uni.getStorageSync('token') || ''
}

function request(options) {
  return new Promise((resolve, reject) => {
    const { url, method = 'GET', data = {}, header = {} } = options
    const base = getBaseUrl()
    const fullUrl = url.startsWith('http') ? url : `${base}${url}`
    const token = getToken()
    uni.request({
      url: fullUrl,
      method, data,
      header: { 'Content-Type': 'application/json', Authorization: token ? `Bearer ${token}` : '', ...header },
      timeout: 30000,
      success(res) {
        if (res.statusCode >= 200 && res.statusCode < 300) {
          // 微信开发者工具在「200 但响应体为空」时会抛
          // "Cannot read properties of null (reading 'bg')"，通常是请求被域名校验
          // 拦截或后端无返回。这里给出明确提示，避免静默崩溃。
          if (res.data == null) {
            uni.showToast({ title: '请求成功但无返回数据', icon: 'none' })
            reject(new Error('empty response body (domain check / backend?)'))
            return
          }
          resolve(res.data)
        }
        else {
          // Handle 401 — token expired, redirect to login
          if (res.statusCode === 401) {
            uni.removeStorageSync('token')
            uni.removeStorageSync('userInfo')
            uni.reLaunch({ url: '/pages/login/login' })
            reject(new Error('登录已过期，请重新登录'))
            return
          }
          let msg = res.data?.detail || '请求失败'
          if (Array.isArray(msg)) msg = msg.map(m => m.msg || m).join('; ')
          if (typeof msg !== 'string') msg = String(msg)
          uni.showToast({ title: msg.slice(0, 50), icon: 'none' })
          reject(new Error(msg))
        }
      },
      fail(err) {
        const errMsg = err && err.errMsg ? err.errMsg : ''
        const isTimeout = /timeout|time out|超时/i.test(errMsg)
        // 区分「超时」与「连接失败」，给出可操作提示，避免只看到 raw timeout。
        const detail = isTimeout
          ? `连接后端超时（${base}）\n可能原因：后端未启动 / 微信开发者工具开启了代理 / 防火墙拦截`
          : `无法连接后端（${base}）\n${errMsg || '网络错误'}`
        uni.showToast({
          title: isTimeout ? '连接后端超时' : '无法连接后端',
          icon: 'none',
          duration: 2500,
        })
        console.error('[request] fail:', fullUrl, err)
        reject(new Error(detail))
      },
    })
  })
}

/**
 * 连接自检：首页用它快速探测后端是否可达，避免盲目等 30s 超时。
 * 命中 /health（见 backend/main.py），5s 短超时。
 */
function pingBackend() {
  return new Promise((resolve) => {
    const base = getBaseUrl()
    const start = Date.now()
    uni.request({
      url: `${base}/health`,
      method: 'GET',
      timeout: 5000,
      success(res) {
        resolve({
          ok: res.statusCode >= 200 && res.statusCode < 300,
          status: res.statusCode,
          url: base,
          ms: Date.now() - start,
          error: null,
        })
      },
      fail(err) {
        resolve({
          ok: false,
          status: 0,
          url: base,
          ms: Date.now() - start,
          error: (err && err.errMsg) || 'network error',
        })
      },
    })
  })
}

/**
 * Upload file (for voice recognition etc.)
 */
function uploadFile(filePath, url, formData = {}) {
  return new Promise((resolve, reject) => {
    const token = getToken()
    const base = getBaseUrl()
    const fullUrl = url.startsWith('http') ? url : `${base}${url}`
    uni.uploadFile({
      url: fullUrl,
      filePath,
      name: 'file',
      formData,
      header: { Authorization: token ? `Bearer ${token}` : '' },
      success(res) {
        if (res.statusCode >= 200 && res.statusCode < 300) {
          resolve(JSON.parse(res.data))
        } else {
          reject(new Error(res.data?.detail || '上传失败'))
        }
      },
      fail: reject,
    })
  })
}

export const http = {
  get: (url, data) => request({ url, method: 'GET', data }),
  post: (url, data) => request({ url, method: 'POST', data }),
  del: (url, data) => request({ url, method: 'DELETE', data }),
  upload: (url, filePath, formData) => uploadFile(filePath, url, formData),
}
export { getBaseUrl, setBaseUrl, pingBackend, DEFAULT_BASE_URL }
