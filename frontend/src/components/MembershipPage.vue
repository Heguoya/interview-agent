<template>
  <div class="membership-page">
    <!-- 未登录 -->
    <div v-if="!authState.token" class="login-card card">
      <div class="login-icon">👑</div>
      <h2>登录后查看会员权益</h2>
      <p>登录即可使用免费版，并解锁付费会员能力。</p>
      <button class="primary-btn" @click="doLogin" :disabled="loading">
        {{ loading ? '登录中…' : (isWeChatBrowser ? '微信一键登录' : '开发模式登录') }}
      </button>
      <p v-if="!isWeChatBrowser" class="dev-login-hint">
        非微信浏览器环境，将使用开发模式登录。
      </p>
    </div>

    <!-- 已登录 -->
    <div v-else>
      <!-- 当前权益卡 -->
      <div class="current-plan card">
        <div class="plan-head">
          <div>
            <div class="plan-name">{{ me.plan_name }}</div>
            <div class="plan-tag" :class="me.is_paid ? 'paid' : 'free'">
              {{ me.is_paid ? '付费会员' : '免费版' }}
            </div>
          </div>
          <button class="link-btn" @click="doLogout">退出登录</button>
        </div>

        <div class="plan-meta">
          <div v-if="me.expire_at"><span>到期</span>{{ fmtExpire(me.expire_at) }}</div>
          <div v-if="me.credits_left"><span>剩余次数</span>{{ me.credits_left }}</div>
          <div><span>每日题量</span>{{ dailyLimitText }}</div>
        </div>

        <div class="features">
          <span v-for="(on, f) in me.features" :key="f" :class="['feat', on ? 'on' : 'off']">
            {{ featLabel(f) }} {{ on ? '✓' : '✗' }}
          </span>
        </div>
      </div>

      <!-- 套餐列表 -->
      <h3 class="section-title">选择套餐</h3>
      <div class="plan-grid">
        <div
          v-for="p in plans"
          :key="p.id"
          class="plan-card card"
          :class="{ current: p.id === me.plan_id, highlight: p.id === 'pro_monthly' }"
        >
          <div v-if="p.id === 'pro_monthly'" class="badge">最受欢迎</div>
          <div class="pc-name">{{ p.name }}</div>
          <div class="pc-price">
            ¥{{ (p.price_cents / 100).toFixed(2) }}
            <span v-if="p.duration_days >= 36500"> / 终身</span>
            <span v-else-if="p.duration_days"> / {{ p.duration_days }}天</span>
          </div>
          <ul class="pc-feats">
            <li v-for="(on, f) in p.features" :key="f" :class="on ? 'on' : 'off'">
              {{ featLabel(f) }}
            </li>
            <li :class="p.llm_enabled ? 'on' : 'off'">AI 智能评估</li>
          </ul>
          <button
            class="buy-btn"
            :disabled="p.id === 'free' || buying"
            @click="buy(p)"
          >
            {{ p.id === me.plan_id ? '当前套餐' : '购买' }}
          </button>
        </div>
      </div>

      <!-- 购买弹窗 -->
      <div v-if="showCheckout" class="modal-mask" @click.self="showCheckout = false">
        <div class="modal card">
          <h3>确认购买 · {{ checkoutPlan.name }}</h3>
          <div class="modal-price">¥{{ (checkoutPlan.price_cents / 100).toFixed(2) }}</div>

          <!-- Loading -->
          <div v-if="buying" class="modal-loading">下单中…</div>

          <!-- 真实微信支付 -->
          <div v-else-if="order && order.pay" class="mock-pay-section">
            <p class="wechat-tip" v-if="!isWeChatBrowser">💡 请在微信浏览器中打开以使用微信支付</p>
            <button class="mock-pay-btn" @click="callWeChatPay" :disabled="paying">
              {{ paying ? '调起支付…' : '微信支付' }}
            </button>
          </div>

          <!-- Mock 支付 -->
          <div v-else-if="order && order.mock_payment" class="mock-pay-section">
            <div class="mock-note">
              ⚠️ 未配置微信支付商户号，当前为 MVP 演示模式。
              点击下方按钮自动激活。
            </div>
            <button v-if="!activated" class="mock-pay-btn" @click="mockPayAndActivate" :disabled="paying">
              {{ paying ? '激活中…' : '💰 模拟支付成功 → 自动激活权益' }}
            </button>
            <div v-if="!activated" class="mock-or">或手动输入激活码</div>
            <div v-if="!activated" class="activate-row">
              <input v-model="activateCode" placeholder="默认: test-activate-2026" @keyup.enter="activate" />
              <button class="primary-btn" :disabled="activating" @click="activate">
                {{ activating ? '激活中…' : '手动激活' }}
              </button>
            </div>
            <div v-if="activated" class="activated-msg">✅ 权益已激活！{{ checkoutPlan.name }} 已生效。</div>
            <div class="order-ref">订单 #{{ order.order_id }}（{{ order.status }}）</div>
          </div>

          <div v-if="msg" class="msg" :class="msgType">{{ msg }}</div>
          <button class="link-btn close-btn" @click="showCheckout = false">关闭</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import api from '../api/request'
import { authState, login, logout } from '../store/auth'

const plans = ref([])
const me = reactive({
  plan_id: 'free',
  plan_name: '免费版',
  is_paid: false,
  credits_left: 0,
  expire_at: null,
  daily_question_limit: 3,
  features: {},
  llm_enabled: false,
})
const loading = ref(false)
const buying = ref(false)
const showCheckout = ref(false)
const checkoutPlan = ref(null)
const order = ref(null)
const activateCode = ref('')
const activating = ref(false)
const msg = ref('')
const msgType = ref('')
const activated = ref(false)
const paying = ref(false)
const isWeChatBrowser = ref(typeof navigator !== 'undefined' && /MicroMessenger/i.test(navigator.userAgent))

const dailyLimitText = computed(() => {
  const l = me.daily_question_limit
  if (l === -1 || l == null) return '不限'
  return `${l} 题/天`
})

function featLabel(f) {
  return (
    {
      follow_up_enabled: '智能追问',
      voice_enabled: '语音面试',
      resume_customization: '简历定制',
      report_export: '报告导出',
    }[f] || f
  )
}
function fmtExpire(iso) {
  try {
    return new Date(iso).toLocaleDateString('zh-CN')
  } catch {
    return iso
  }
}

async function loadPlans() {
  try {
    const r = await api.get('/billing/plans')
    plans.value = r.data
  } catch (e) {
    console.error('load plans failed:', e)
  }
}
async function loadMe() {
  if (!authState.token) return
  try {
    const r = await api.get('/billing/me')
    Object.assign(me, r.data)
  } catch (e) {
    console.error('load me failed:', e)
  }
}
async function doLogin() {
  loading.value = true
  try {
    if (isWeChatBrowser.value) {
      // 微信浏览器 → 跳转 OAuth2 授权页
      const appid = ''  // 由 .env WX_APPID 提供，前端可只读注入
      const redirectUri = encodeURIComponent(window.location.origin + '/#/auth/callback')
      window.location.href =
        'https://open.weixin.qq.com/connect/oauth2/authorize' +
        `?appid=${appid}` +
        `&redirect_uri=${redirectUri}` +
        '&response_type=code' +
        '&scope=snsapi_userinfo' +
        '&state=app' +
        '#wechat_redirect'
      return
    }
    // 非微信 → 开发模式 mock 登录
    const ok = await login()
    if (ok) await loadMe()
    else msg.value = '登录失败'
  } finally {
    loading.value = false
  }
}
function doLogout() {
  logout()
  Object.assign(me, {
    plan_id: 'free',
    plan_name: '免费版',
    is_paid: false,
    credits_left: 0,
    expire_at: null,
    daily_question_limit: 3,
    features: {},
    llm_enabled: false,
  })
  plans.value = []
}
async function buy(p) {
  if (!authState.token) {
    await doLogin()
    if (!authState.token) return
  }
  buying.value = true
  checkoutPlan.value = p
  order.value = null
  msg.value = ''
  msgType.value = ''
  showCheckout.value = true
  try {
    const r = await api.post('/billing/create_order', { plan_id: p.id })
    order.value = r.data
  } catch (e) {
    msg.value = '下单失败：' + (e.response?.data?.detail || e.message)
    msgType.value = 'err'
  } finally {
    buying.value = false
  }
}
async function activate() {
  if (!activateCode.value) {
    msg.value = '请输入激活码'
    msgType.value = 'err'
    return
  }
  activating.value = true
  msg.value = ''
  msgType.value = ''
  try {
    const r = await api.post('/billing/activate', {
      code: activateCode.value,
      plan_id: checkoutPlan.value.id,
    })
    msg.value = r.data.message || '激活成功！权益已生效'
    msgType.value = 'ok'
    await loadMe()
  } catch (e) {
    msg.value = '激活失败：' + (e.response?.data?.detail || e.message)
    msgType.value = 'err'
  } finally {
    activating.value = false
  }
}

async function mockPayAndActivate() {
  // One-click mock payment: auto-activate with the default test code.
  paying.value = true
  msg.value = ''
  msgType.value = ''
  activateCode.value = 'test-activate-2026'
  try {
    const r = await api.post('/billing/activate', {
      code: 'test-activate-2026',
      plan_id: checkoutPlan.value.id,
    })
    activated.value = true
    msg.value = '🎉 权益激活成功！' + checkoutPlan.value.name + ' 已生效。'
    msgType.value = 'ok'
    await loadMe()
  } catch (e) {
    msg.value = '激活失败：' + (e.response?.data?.detail || e.message) + '。可尝试手动输入激活码。'
    msgType.value = 'err'
  } finally {
    paying.value = false
  }
}

function callWeChatPay() {
  // Real WeChat Pay JSAPI — only works in WeChat browser.
  if (!order.value?.pay) return
  if (typeof wx === 'undefined' || !wx.chooseWXPayment) {
    msg.value = '请在微信浏览器中打开以使用微信支付'
    msgType.value = 'err'
    return
  }
  const p = order.value.pay
  paying.value = true
  wx.chooseWXPayment({
    timestamp: p.timeStamp,
    nonceStr: p.nonceStr,
    package: p.package,
    signType: p.signType,
    paySign: p.paySign,
    success: () => {
      msg.value = '支付成功！权益已发放。'
      msgType.value = 'ok'
      loadMe()
    },
    cancel: () => {
      msg.value = '支付已取消'
      msgType.value = 'err'
    },
    fail: (e) => {
      msg.value = '支付失败：' + (e.errMsg || '未知错误')
      msgType.value = 'err'
    },
    complete: () => { paying.value = false },
  })
}

onMounted(() => {
  loadPlans()
  loadMe()
})
</script>

<style scoped>
.membership-page {
  max-width: 900px;
  margin: 0 auto;
  color: #333;
}
.card {
  background: #fff;
  border-radius: 16px;
  padding: 24px;
  box-shadow: 0 8px 30px rgba(0, 0, 0, 0.08);
}
.login-card {
  text-align: center;
  padding: 48px 24px;
}
.login-icon {
  font-size: 3rem;
  margin-bottom: 12px;
}
.login-card h2 {
  font-size: 1.4rem;
  margin-bottom: 8px;
}
.login-card p {
  color: #666;
  margin-bottom: 24px;
}

.current-plan {
  margin-bottom: 28px;
}
.plan-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
}
.plan-name {
  font-size: 1.5rem;
  font-weight: 700;
}
.plan-tag {
  display: inline-block;
  margin-top: 6px;
  padding: 3px 12px;
  border-radius: 20px;
  font-size: 0.8rem;
}
.plan-tag.free {
  background: #eef2ff;
  color: #667eea;
}
.plan-tag.paid {
  background: linear-gradient(135deg, #667eea, #764ba2);
  color: #fff;
}
.link-btn {
  background: none;
  border: none;
  color: #888;
  cursor: pointer;
  font-size: 0.9rem;
  text-decoration: underline;
}
.plan-meta {
  display: flex;
  gap: 24px;
  margin: 18px 0;
  flex-wrap: wrap;
}
.plan-meta > div {
  display: flex;
  flex-direction: column;
}
.plan-meta span {
  font-size: 0.78rem;
  color: #999;
}
.plan-meta > div {
  font-size: 1.05rem;
  font-weight: 600;
}
.features {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}
.feat {
  padding: 4px 12px;
  border-radius: 20px;
  font-size: 0.85rem;
}
.feat.on {
  background: #e8f5e9;
  color: #2e7d32;
}
.feat.off {
  background: #f5f5f5;
  color: #bbb;
  text-decoration: line-through;
}

.section-title {
  font-size: 1.2rem;
  margin: 8px 0 16px;
  color: #444;
}
.plan-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 16px;
}
.plan-card {
  position: relative;
  display: flex;
  flex-direction: column;
  border: 2px solid transparent;
}
.plan-card.current {
  border-color: #c8d0ff;
}
.plan-card.highlight {
  border-color: #667eea;
}
.badge {
  position: absolute;
  top: -10px;
  right: 16px;
  background: linear-gradient(135deg, #667eea, #764ba2);
  color: #fff;
  font-size: 0.72rem;
  padding: 3px 10px;
  border-radius: 20px;
}
.pc-name {
  font-weight: 700;
  font-size: 1.05rem;
}
.pc-price {
  font-size: 1.5rem;
  font-weight: 800;
  color: #667eea;
  margin: 8px 0;
}
.pc-price span {
  font-size: 0.85rem;
  color: #999;
  font-weight: 500;
}
.pc-feats {
  list-style: none;
  margin: 0 0 16px;
  padding: 0;
  flex: 1;
}
.pc-feats li {
  padding: 4px 0;
  font-size: 0.9rem;
}
.pc-feats li.on {
  color: #333;
}
.pc-feats li.on::before {
  content: '✓ ';
  color: #2e7d32;
}
.pc-feats li.off {
  color: #bbb;
  text-decoration: line-through;
}
.buy-btn {
  padding: 10px;
  border: none;
  border-radius: 10px;
  background: linear-gradient(135deg, #667eea, #764ba2);
  color: #fff;
  font-weight: 600;
  cursor: pointer;
}
.buy-btn:disabled {
  background: #e0e0e0;
  color: #999;
  cursor: not-allowed;
}

.primary-btn {
  padding: 12px 28px;
  border: none;
  border-radius: 10px;
  background: linear-gradient(135deg, #667eea, #764ba2);
  color: #fff;
  font-weight: 600;
  cursor: pointer;
}
.primary-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.modal-mask {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 50;
}
.modal {
  width: 420px;
  max-width: 92vw;
}
.modal h3 {
  margin-bottom: 12px;
}
.modal-price {
  font-size: 2rem;
  font-weight: 800;
  color: #667eea;
  margin-bottom: 12px;
}
.mock-note {
  font-size: 0.82rem;
  color: #b26a00;
  background: #fff8e1;
  padding: 10px 12px;
  border-radius: 8px;
  margin-bottom: 16px;
  line-height: 1.5;
}
.mock-note code {
  background: #ffe0b2;
  padding: 1px 5px;
  border-radius: 4px;
}
.order-info {
  font-size: 0.9rem;
  color: #388e3c;
  margin-bottom: 12px;
}
.activate-row {
  display: flex;
  gap: 8px;
}
.activate-row input {
  flex: 1;
  padding: 10px 12px;
  border: 2px solid #e0e0e0;
  border-radius: 8px;
  font-size: 0.95rem;
}
.activate-row input:focus {
  border-color: #667eea;
  outline: none;
}
.msg {
  margin-top: 12px;
  font-size: 0.9rem;
  padding: 8px 12px;
  border-radius: 8px;
}
.msg.ok {
  background: #e8f5e9;
  color: #2e7d32;
}
.msg.err {
  background: #ffebee;
  color: #c62828;
}
.close-btn {
  margin-top: 16px;
  display: block;
}
.dev-login-hint {
  font-size: 0.78rem;
  color: #999;
  margin-top: 10px;
}
.mock-pay-section {
  margin: 12px 0;
}
.mock-note {
  font-size: 0.82rem;
  color: #b26a00;
  background: #fff8e1;
  padding: 10px 12px;
  border-radius: 8px;
  margin-bottom: 16px;
  line-height: 1.5;
}
.mock-pay-btn {
  display: block;
  width: 100%;
  padding: 16px;
  border: none;
  border-radius: 12px;
  background: linear-gradient(135deg, #43a047, #2e7d32);
  color: #fff;
  font-size: 1.1rem;
  font-weight: 700;
  cursor: pointer;
  transition: transform 0.15s;
}
.mock-pay-btn:hover { transform: scale(1.02); }
.mock-pay-btn:disabled { opacity: 0.6; cursor: not-allowed; }
.mock-or {
  text-align: center;
  color: #999;
  font-size: 0.85rem;
  margin: 12px 0 8px;
}
.activate-row {
  display: flex;
  gap: 8px;
}
.activate-row input {
  flex: 1;
  padding: 10px 12px;
  border: 2px solid #e0e0e0;
  border-radius: 8px;
  font-size: 0.95rem;
}
.activate-row input:focus {
  border-color: #667eea;
  outline: none;
}
.activated-msg {
  text-align: center;
  color: #2e7d32;
  font-weight: 600;
  padding: 16px;
  background: #e8f5e9;
  border-radius: 10px;
  margin-bottom: 12px;
}
.order-ref {
  text-align: center;
  font-size: 0.78rem;
  color: #aaa;
  margin-top: 8px;
}
.modal-loading {
  text-align: center;
  color: #999;
  padding: 20px;
}
.wechat-tip {
  font-size: 0.85rem;
  color: #b26a00;
  background: #fff8e1;
  padding: 8px 12px;
  border-radius: 8px;
  margin-bottom: 12px;
}
</style>
