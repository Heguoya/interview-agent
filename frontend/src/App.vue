<template>
  <div class="app-container">
    <!-- 装饰光晕 -->
    <div class="pc-orb pc-orb-1"></div>
    <div class="pc-orb pc-orb-2"></div>
    <div class="pc-orb pc-orb-3"></div>

    <!-- 微信 OAuth2 回调处理（静默，不渲染） -->
    <div v-if="oAuthProcessing" class="oauth-loading">
      <div class="oauth-spinner"></div>
      <p>微信登录中，请稍候…</p>
    </div>

    <!-- 主界面 -->
    <template v-else>
      <header class="app-header">
        <div class="brand">
          <div class="brand-logo">🤖</div>
          <div>
            <h1>AI 面试 Agent</h1>
            <p>技术面试模拟 · 智能评估</p>
          </div>
        </div>
        <nav class="nav-tabs">
          <button
            :class="['nav-btn', currentView === 'interview' && 'active']"
            @click="currentView = 'interview'"
          >
            🎯 面试
          </button>
          <button
            :class="['nav-btn', currentView === 'membership' && 'active']"
            @click="currentView = 'membership'"
          >
            👑 会员中心
          </button>
        </nav>
      </header>

      <main class="app-main">
        <template v-if="currentView === 'interview'">
          <div class="mode-switch">
            <button
              @click="useRagMode = false"
              :class="['mode-btn', !useRagMode && 'active']"
            >
              🎯 普通模式
            </button>
            <button
              @click="useRagMode = true"
              :class="['mode-btn', useRagMode && 'active']"
            >
              🧠 RAG 模式
            </button>
          </div>
          <RagInterview v-if="useRagMode" />
          <InterviewPage v-else />
        </template>

        <MembershipPage v-else />
      </main>
    </template>
  </div>
</template>

<script>
import { ref, onMounted } from 'vue'
import InterviewPage from './components/InterviewPage.vue'
import RagInterview from './components/RagInterview.vue'
import MembershipPage from './components/MembershipPage.vue'
import api from './api/request'
import { authState, setToken } from './store/auth'

export default {
  name: 'App',
  components: {
    InterviewPage,
    RagInterview,
    MembershipPage,
  },
  setup() {
    const useRagMode = ref(false)
    const currentView = ref('interview')
    const oAuthProcessing = ref(false)

    async function handleOAuthCallback() {
      // Detect WeChat OAuth2 callback: #/auth/callback?code=xxx&state=YYY
      const hash = window.location.hash
      const m = hash.match(/^#\/auth\/callback\?code=([^&]+)(&|$)/)
      if (!m) return false

      const code = m[1]
      // Clean the hash before proceeding.
      window.history.replaceState(null, '', '/')
      oAuthProcessing.value = true

      try {
        const r = await api.post('/auth/wx-h5-login', { code })
        setToken(r.data.token)
        currentView.value = 'interview'
      } catch (e) {
        console.error('OAuth login failed:', e)
        alert('微信登录失败，请重试')
      } finally {
        oAuthProcessing.value = false
      }
      return true
    }

    onMounted(async () => {
      const handled = await handleOAuthCallback()
      if (!handled && !authState.token) {
        // Not an OAuth callback and no token — stay on interview page
      }
    })

    return { useRagMode, currentView, oAuthProcessing }
  },
}
</script>

<style>
* {
  margin: 0;
  padding: 0;
  box-sizing: border-box;
}

body {
  font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
  background:
    radial-gradient(820px 520px at 8% -5%, rgba(129, 140, 248, 0.22), transparent 58%),
    radial-gradient(720px 520px at 98% 4%, rgba(217, 70, 239, 0.18), transparent 56%),
    radial-gradient(820px 620px at 50% 116%, rgba(139, 92, 246, 0.2), transparent 58%),
    linear-gradient(135deg, #eef2ff 0%, #f5f3ff 48%, #fdf2ff 100%);
  min-height: 100vh;
  color: #1e1b4b;
}

.app-container {
  max-width: 1200px;
  margin: 0 auto;
  padding: 28px 20px 40px;
  position: relative;
  z-index: 1;
}

.app-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 16px;
  margin-bottom: 26px;
}

.brand { display: flex; align-items: center; gap: 14px; }
.brand-logo {
  width: 46px; height: 46px; border-radius: 14px;
  background: linear-gradient(135deg, #6366f1, #d946ef);
  display: flex; align-items: center; justify-content: center; font-size: 1.4rem;
  box-shadow: 0 12px 26px -10px rgba(124, 58, 237, 0.6);
}
.brand h1 {
  font-size: 1.55rem;
  font-weight: 800;
  letter-spacing: -0.02em;
  background: linear-gradient(135deg, #6366f1, #8b5cf6, #d946ef);
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
}
.brand p {
  font-size: 0.85rem;
  color: #8b85a8;
  margin-top: 2px;
}

.nav-tabs { display: flex; gap: 8px; background: rgba(255, 255, 255, 0.55); padding: 6px; border-radius: 999px; border: 1px solid rgba(255, 255, 255, 0.7); backdrop-filter: blur(12px); box-shadow: 0 8px 24px -12px rgba(79, 70, 229, 0.3); }
.nav-btn {
  padding: 10px 22px;
  border: none;
  border-radius: 999px;
  background: transparent;
  color: #4b4565;
  cursor: pointer;
  font-size: 0.95rem;
  font-weight: 600;
  transition: all 0.3s ease;
}
.nav-btn:hover { color: #6366f1; }
.nav-btn.active {
  background: linear-gradient(135deg, #6366f1, #d946ef);
  color: #fff;
  box-shadow: 0 10px 22px -8px rgba(124, 58, 237, 0.55);
}

.mode-switch {
  display: flex;
  gap: 8px;
  justify-content: center;
  margin-bottom: 22px;
}
.mode-btn {
  padding: 10px 22px;
  border: 1px solid rgba(255, 255, 255, 0.7);
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.5);
  color: #4b4565;
  cursor: pointer;
  transition: all 0.3s ease;
  font-size: 0.92rem;
  font-weight: 600;
  backdrop-filter: blur(12px);
}
.mode-btn:hover { color: #6366f1; border-color: rgba(99, 102, 241, 0.4); }
.mode-btn.active {
  background: linear-gradient(135deg, #6366f1, #d946ef);
  border-color: transparent;
  color: #fff;
  box-shadow: 0 10px 22px -8px rgba(124, 58, 237, 0.55);
}

.app-main {
  background: rgba(255, 255, 255, 0.55);
  border-radius: 26px;
  padding: 30px;
  border: 1px solid rgba(255, 255, 255, 0.7);
  box-shadow: 0 24px 60px -22px rgba(79, 70, 229, 0.32);
  backdrop-filter: blur(18px) saturate(135%);
  -webkit-backdrop-filter: blur(18px) saturate(135%);
}

/* OAuth 授权登录中 */
.oauth-loading {
  text-align: center;
  padding: 90px 20px;
  color: #4b4565;
  font-size: 1.05rem;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 18px;
}
.oauth-spinner {
  width: 38px; height: 38px; border-radius: 50%;
  border: 4px solid rgba(99, 102, 241, 0.2); border-top-color: #6366f1;
  animation: pc-spin 0.8s linear infinite;
}
@keyframes pc-spin { to { transform: rotate(360deg); } }

/* ---- 公众号 H5 响应式适配 ---- */
@media (max-width: 640px) {
  .app-container { padding: 16px 12px 28px; }
  .app-header { flex-direction: column; align-items: center; gap: 12px; margin-bottom: 18px; }
  .brand h1 { font-size: 1.35rem; }
  .brand p { font-size: 0.78rem; }
  .nav-btn { font-size: 0.85rem; padding: 9px 18px; }
  .app-main { border-radius: 20px 20px 0 0; padding: 20px 14px; min-height: calc(100vh - 130px); }
  .mode-btn { font-size: 0.85rem; padding: 9px 18px; }
  body { background: linear-gradient(135deg, #eef2ff 0%, #f5f3ff 50%, #fdf2ff 100%); }
}
</style>
