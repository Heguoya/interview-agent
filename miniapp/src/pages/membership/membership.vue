<template>
  <view class="container">
    <!-- Login Gate -->
    <template v-if="!isLoggedIn">
      <view class="login-gate">
        <text class="gate-icon">💎</text>
        <text class="gate-title">会员中心</text>
        <text class="gate-desc">登录后查看权益与套餐</text>
        <!-- #ifdef MP-WEIXIN -->
        <button class="btn-primary login-btn" @tap="wxLogin">微信一键登录</button>
        <!-- #endif -->
        <button class="btn-link" @tap="guestLogin">跳过，游客模式</button>
      </view>
    </template>

    <!-- Logged in: membership content -->
    <template v-else>
      <view class="loading" v-if="loading">
        <text>加载中...</text>
      </view>
      <template v-else>
        <!-- Current plan card -->
        <view class="card plan-card" :class="['plan-' + (membership.tier || 'free')]">
          <text class="plan-name">{{ membership.plan_name || '免费版' }}</text>
          <text class="plan-status" v-if="membership.is_paid">✅ 已激活</text>
          <text class="plan-status" v-else>🔓 免费版</text>
          <view class="plan-detail" v-if="membership.expire_at">
            <text class="plan-label">到期时间</text>
            <text class="plan-val">{{ membership.expire_at.slice(0, 10) }}</text>
          </view>
          <view class="plan-detail" v-if="membership.credits_left">
            <text class="plan-label">剩余次数</text>
            <text class="plan-val">{{ membership.credits_left }} 次</text>
          </view>
        </view>

        <!-- Plan catalog -->
        <view class="section-title">选择套餐</view>
        <view v-for="p in plans" :key="p.id" class="card plan-option" v-if="p.model !== 'free'" @tap="showPurchase(p)">
          <view class="po-left">
            <text class="po-name">{{ p.name }}</text>
            <text class="po-desc" v-if="p.credits">{{ p.credits }} 次问答</text>
            <text class="po-desc" v-else-if="p.duration_days">时长 {{ Math.round(p.duration_days / 30) }} 个月</text>
          </view>
          <view class="po-right">
            <text class="po-price">¥{{ (p.price_cents / 100).toFixed(0) }}</text>
            <text class="po-unit" v-if="p.duration_days">/月</text>
          </view>
        </view>

        <!-- Features comparison -->
        <view class="section-title">功能对比</view>
        <view class="card feature-table">
          <view class="ft-row" v-for="(f, k) in featureList" :key="k">
            <text class="ft-label">{{ f.label }}</text>
            <view class="ft-tags">
              <text :class="['ft-tag', currentFeatures[k] ? 'ft-on' : 'ft-off']">
                {{ currentFeatures[k] ? '✅' : '—' }}
              </text>
            </view>
          </view>
        </view>
      </template>
    </template>

    <!-- Purchase Modal -->
    <view class="modal-overlay" v-if="showModal" @tap="showModal = false">
      <view class="modal" @tap.stop>
        <text class="modal-title">确认购买</text>
        <text class="modal-plan">{{ selectedPlan?.name }}</text>
        <text class="modal-price">¥{{ ((selectedPlan?.price_cents || 0) / 100).toFixed(2) }}</text>

        <!-- 下单中 -->
        <view class="modal-loading" v-if="ordering">
          <text>下单中…</text>
        </view>

        <!-- 真实微信支付（小程序内） -->
        <view v-else-if="orderResult && orderResult.pay" class="modal-mock">
          <text class="mock-label">微信支付</text>
          <button class="btn-primary" @tap="handleWxPay">确认支付</button>
        </view>

        <!-- Mock 支付 -->
        <view v-else-if="orderResult" class="modal-mock">
          <button class="mock-pay-btn" @tap="mockPayAndActivate" :disabled="activating">
            {{ activating ? '激活中…' : '💰 模拟支付成功 → 自动激活权益' }}
          </button>
          <text class="mock-or">或</text>
          <view class="mock-row">
            <input class="mock-input" v-model="activationCode" placeholder="默认: test-activate-2026" />
            <button class="btn-primary" :disabled="activating" @tap="handleActivate">激活</button>
          </view>
          <text class="order-ref">订单 #{{ orderResult.order_id }}</text>
        </view>

        <text class="mock-feedback" :class="activationResult?.startsWith('✅') ? 'ok' : 'err'" v-if="activationResult">{{ activationResult }}</text>
        <view class="modal-actions">
          <button class="btn-cancel" @tap="showModal = false">关闭</button>
        </view>
      </view>
    </view>
  </view>
</template>

<script setup>
import { ref, computed } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { http } from '../../api/request.js'

const isLoggedIn = ref(!!uni.getStorageSync('token'))
const loading = ref(false)
const membership = ref({})
const plans = ref([])
const showModal = ref(false)
const selectedPlan = ref(null)
const orderResult = ref(null)
const ordering = ref(false)
const activating = ref(false)
const activationCode = ref('test-activate-2026')
const activationResult = ref('')

// Feature mapping (item.order matches the member features order)
const featureList = [
  { label: '每日答题', key: 'daily_question_limit' },
  { label: 'AI 评估', key: 'llm_enabled' },
  { label: '追问功能', key: 'follow_up_enabled' },
  { label: '语音面试', key: 'voice_enabled' },
  { label: '简历定制', key: 'resume_customization' },
  { label: '报告导出', key: 'report_export' },
]

const currentFeatures = computed(() => {
  const m = membership.value
  const features = m.features || {}
  return {
    follow_up_enabled: !!features.follow_up_enabled,
    voice_enabled: !!features.voice_enabled,
    resume_customization: !!features.resume_customization,
    report_export: !!features.report_export,
    llm_enabled: !!m.llm_enabled,
    daily_question_limit: m.daily_question_limit !== 0,
  }
})

onShow(() => {
  loadData()
})

async function loadData() {
  const token = uni.getStorageSync('token')
  isLoggedIn.value = !!token
  if (!token) return
  loading.value = true
  try {
    const [me, p] = await Promise.all([
      http.get('/api/billing/me'),
      http.get('/api/billing/plans'),
    ])
    membership.value = me
    plans.value = p
  } catch (e) {
    uni.showToast({ title: '加载失败', icon: 'none' })
  } finally {
    loading.value = false
  }
}

function showPurchase(plan) {
  selectedPlan.value = plan
  orderResult.value = null
  activationCode.value = 'test-activate-2026'
  activationResult.value = ''
  showModal.value = true
  // 下单 — 弹窗显示后自动触发
  setTimeout(() => { if (showModal.value) createOrder() }, 100)
}

async function createOrder() {
  if (!selectedPlan.value || ordering.value) return
  ordering.value = true
  try {
    const res = await http.post('/api/billing/create_order', { plan_id: selectedPlan.value.id })
    orderResult.value = res
  } catch (e) {
    activationResult.value = '❌ 下单失败：' + ((e && e.detail) || '网络错误')
    setTimeout(() => { showModal.value = false }, 2000)
  } finally {
    ordering.value = false
  }
}

async function mockPayAndActivate() {
  activating.value = true
  activationResult.value = ''
  try {
    const res = await http.post('/api/billing/activate', {
      code: 'test-activate-2026',
      plan_id: selectedPlan.value.id,
    })
    activationResult.value = '✅ ' + (res.message || '权益已激活！')
    setTimeout(() => { showModal.value = false; loadData() }, 1200)
  } catch (e) {
    activationResult.value = '❌ 激活失败，请手动输入激活码'
  } finally {
    activating.value = false
  }
}

async function handleWxPay() {
  // 小程序真实微信支付 — 使用 uni.requestPayment
  if (!orderResult.value?.pay) {
    activationResult.value = '❌ 缺少支付参数'
    return
  }
  const pay = orderResult.value.pay
  uni.requestPayment({
    provider: 'wxpay',
    timeStamp: pay.timeStamp,
    nonceStr: pay.nonceStr,
    package: pay.package,
    signType: pay.signType,
    paySign: pay.paySign,
    success: () => {
      activationResult.value = '✅ 支付成功！权益已发放'
      setTimeout(() => { showModal.value = false; loadData() }, 1500)
    },
    fail: (e) => {
      activationResult.value = '❌ 支付失败：' + (e.errMsg || '用户取消')
    },
  })
}

async function handleActivate() {
  const code = activationCode.value.trim()
  if (!code || !selectedPlan.value) return
  activating.value = true
  try {
    const res = await http.post('/api/billing/activate', {
      code, plan_id: selectedPlan.value.id,
    })
    activationResult.value = '✅ ' + (res.message || '激活成功！')
    setTimeout(() => { showModal.value = false; loadData() }, 1500)
  } catch (e) {
    activationResult.value = '❌ 激活失败：' + ((e && e.detail) || '验证码错误')
  } finally {
    activating.value = false
  }
}

function wxLogin() {
  // #ifdef MP-WEIXIN
  uni.login({
    provider: 'weixin',
    success(res) {
      http.post('/api/auth/wx-login', { code: res.code }).then(data => {
        uni.setStorageSync('token', data.token)
        uni.setStorageSync('userInfo', { authType: 'wechat' })
        uni.showToast({ title: '登录成功', icon: 'success' })
        loadData()
      }).catch(() => {
        uni.showToast({ title: '登录失败', icon: 'none' })
      })
    },
    fail() { uni.showToast({ title: '微信登录失败', icon: 'none' }) },
  })
  // #endif
}

function guestLogin() {
  uni.setStorageSync('isGuest', true)
  isLoggedIn.value = true
  loadData()
}
</script>

<style>
page { background: #f5f5f5; }
.container { padding: 30rpx; }
.login-gate { display: flex; flex-direction: column; align-items: center; padding: 80rpx 0; }
.gate-icon { font-size: 80rpx; margin-bottom: 24rpx; }
.gate-title { font-size: 36rpx; font-weight: 700; color: #333; margin-bottom: 12rpx; }
.gate-desc { font-size: 26rpx; color: #999; margin-bottom: 40rpx; }
.login-btn { width: 80%; margin-bottom: 20rpx; }
.btn-link { background: none; border: none; color: #667eea; font-size: 26rpx; text-align: center; width: 80%; }
.loading { text-align: center; padding: 80rpx 0; color: #999; }
.plan-card { border-left: 8rpx solid #52c41a; padding: 30rpx; }
.plan-free { border-left-color: #e0e0e0; }
.plan-option { display: flex; justify-content: space-between; align-items: center; padding: 30rpx; }
.plan-name { font-size: 32rpx; font-weight: 700; color: #333; display: block; margin-bottom: 8rpx; }
.plan-status { font-size: 26rpx; color: #52c41a; display: block; margin-bottom: 16rpx; }
.plan-detail { display: flex; justify-content: space-between; font-size: 24rpx; color: #666; margin-top: 8rpx; }
.plan-label { color: #999; }
.section-title { font-size: 30rpx; font-weight: 600; color: #333; margin: 30rpx 0 16rpx; }
.po-left { flex: 1; }
.po-name { font-size: 28rpx; font-weight: 600; color: #333; display: block; }
.po-desc { font-size: 22rpx; color: #999; margin-top: 4rpx; }
.po-right { text-align: right; }
.po-price { font-size: 36rpx; font-weight: 700; color: #e4393c; }
.po-unit { font-size: 22rpx; color: #e4393c; }
.feature-table { padding: 20rpx; }
.ft-row { display: flex; justify-content: space-between; align-items: center; padding: 16rpx 0; border-bottom: 1rpx solid #f0f0f0; }
.ft-label { font-size: 26rpx; color: #333; }
.ft-tags { display: flex; gap: 8rpx; }
.ft-tag { font-size: 28rpx; }
.modal-overlay { position: fixed; top: 0; left: 0; right: 0; bottom: 0; background: rgba(0,0,0,0.5); z-index: 99; display: flex; justify-content: center; align-items: center; }
.modal { background: #fff; border-radius: 24rpx; width: 80%; max-height: 80vh; overflow-y: auto; padding: 40rpx; }
.modal-title { font-size: 32rpx; font-weight: 700; text-align: center; margin-bottom: 24rpx; }
.modal-plan { font-size: 28rpx; text-align: center; color: #e4393c; margin-bottom: 8rpx; }
.modal-price { font-size: 48rpx; font-weight: 800; text-align: center; color: #e4393c; margin-bottom: 24rpx; }
.modal-actions { display: flex; gap: 20rpx; justify-content: center; margin-bottom: 24rpx; }
.btn-cancel { background: #f5f5f5; border: none; color: #999; font-size: 28rpx; padding: 20rpx 40rpx; border-radius: 40rpx; }
.modal-mock { border-top: 1rpx solid #f0f0f0; padding-top: 20rpx; display: flex; flex-direction: column; align-items: center; gap: 12rpx; }
.mock-label { font-size: 24rpx; color: #999; }
.mock-pay-btn {
  width: 100%; padding: 20rpx;
  background: linear-gradient(135deg, #43a047, #2e7d32);
  color: #fff; border: none; border-radius: 40rpx;
  font-size: 28rpx; font-weight: 700; text-align: center;
}
.mock-or { font-size: 22rpx; color: #ccc; }
.mock-row { display: flex; gap: 12rpx; width: 100%; }
.order-ref { font-size: 20rpx; color: #bbb; }
.modal-loading { text-align: center; padding: 30rpx; color: #999; }
.mock-feedback.ok { color: #2e7d32; }
.mock-feedback.err { color: #d32f2f; }
.mock-text { font-size: 24rpx; color: #666; }
.mock-hint { font-size: 22rpx; color: #fa8c16; text-align: center; }
.mock-input { border: 2rpx solid #e0e0e0; border-radius: 12rpx; padding: 16rpx; width: 80%; font-size: 26rpx; }
.mock-feedback { font-size: 26rpx; color: #52c41a; }
</style>
