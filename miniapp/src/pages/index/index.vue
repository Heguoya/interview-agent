<template>
  <view class="container">
    <!-- 后端连接状态自检：不可达时给出明确提示，点击可临时修改后端地址（无需重新构建） -->
    <view v-if="!backend.ok" class="conn-banner" @tap="editBaseUrl">
      <text class="conn-icon">⚠️</text>
      <view class="conn-text">
        <text class="conn-title">无法连接后端：{{ backend.url }}</text>
        <text class="conn-sub">点击修改地址 · 检查后端是否启动 / 微信开发者工具代理 / 防火墙（错误：{{ backend.error }}）</text>
      </view>
    </view>
    <view v-else class="conn-ok">
      <text class="conn-icon">✅</text>
      <text class="conn-sub">后端已连接（{{ backend.url }} · {{ backend.ms }}ms）</text>
    </view>

    <view class="header">
      <text class="title">AI 面试教练</text>
      <text class="subtitle">基于知识库的智能面试模拟</text>
    </view>
    <view class="card">
      <text class="label">目标岗位</text>
      <view class="option-grid">
        <view v-for="pos in positions" :key="pos.value"
          :class="['option-item', store.position === pos.value && 'active']"
          @tap="store.position = pos.value">
          <text>{{ pos.label }}</text>
        </view>
      </view>
    </view>
    <view class="card">
      <text class="label">面试级别</text>
      <view class="option-grid">
        <view v-for="lv in levels" :key="lv.value"
          :class="['option-item', store.level === lv.value && 'active']"
          @tap="store.level = lv.value">
          <text>{{ lv.label }}</text>
        </view>
      </view>
    </view>
    <view class="card">
      <text class="label">技术方向（可多选）</text>
      <view class="option-grid">
        <view v-for="tech in techOptions" :key="tech"
          :class="['tech-tag', store.techStack.includes(tech) && 'active']"
          @tap="toggleTech(tech)">
          <text>{{ tech }}</text>
        </view>
      </view>
    </view>
    <view class="card">
      <text class="label">题目数量: {{ store.questionCount }} 题</text>
      <slider :value="store.questionCount" :min="3" :max="10" :step="1"
        activeColor="#667eea" @change="onCountChange" />
    </view>
    <button class="btn-primary start-btn" :disabled="store.loading" @tap="handleStart">
      <text v-if="!store.loading">开始面试</text>
      <text v-else>正在生成题目...</text>
    </button>
  </view>
</template>

<script setup>
import { ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import { useInterviewStore } from '../../stores/interview.js'
import { getBaseUrl, setBaseUrl, pingBackend } from '../../api/request.js'

const store = useInterviewStore()

// ── 后端连接自检 ──
const backend = ref({ ok: true, url: '', error: '', ms: 0 })
async function checkBackend() {
  const r = await pingBackend()
  backend.value = { ok: r.ok, url: r.url, error: r.error, ms: r.ms }
}
async function editBaseUrl() {
  const cur = getBaseUrl()
  uni.showModal({
    title: '修改后端地址（无需重新构建）',
    editable: true,
    placeholderText: 'http://192.168.1.21:8000',
    content: cur,
    confirmText: '保存并重连',
    success: async (res) => {
      if (res.confirm && res.content && res.content.trim()) {
        setBaseUrl(res.content.trim())
        uni.showToast({ title: '已保存，正在重连...', icon: 'none' })
        await checkBackend()
      }
    },
  })
}
onLoad(() => { checkBackend() })
onShow(() => { checkBackend() })

const positions = [
  { label: 'Java 开发', value: 'Java Developer' },
  { label: '架构师', value: 'Architect' },
  { label: '前端开发', value: 'Frontend Developer' },
  { label: 'Python', value: 'Python Developer' },
  { label: 'Go', value: 'Go Developer' },
]
const levels = [
  { label: 'P5', value: 'P5' }, { label: 'P6', value: 'P6' },
  { label: 'P7', value: 'P7' }, { label: 'Staff', value: 'Staff' },
]
const techOptions = [
  'Java', 'JVM', 'Spring', 'MySQL', 'Redis', 'Kafka',
  'Docker', 'K8s', '分布式', 'System Design', 'Go', 'Python', 'AI',
]

function toggleTech(tech) {
  const idx = store.techStack.indexOf(tech)
  if (idx >= 0) { if (store.techStack.length > 1) store.techStack.splice(idx, 1) }
  else store.techStack.push(tech)
}
function onCountChange(e) { store.questionCount = e.detail.value }
async function handleStart() {
  if (!store.techStack.length) { uni.showToast({ title: '请选择技术方向', icon: 'none' }); return }
  try {
    await store.start()
    uni.navigateTo({ url: '/pages/interview/interview' })
  } catch (e) { console.error('Start failed:', e) }
}
</script>

<style scoped>
.conn-banner {
  display: flex; align-items: flex-start; gap: 12rpx;
  background: #fff1f0; border: 2rpx solid #ffccc7; border-radius: 12rpx;
  padding: 20rpx 24rpx; margin-bottom: 24rpx;
}
.conn-ok {
  display: flex; align-items: center; gap: 10rpx;
  background: #f6ffed; border: 2rpx solid #b7eb8f; border-radius: 12rpx;
  padding: 14rpx 24rpx; margin-bottom: 24rpx;
}
.conn-icon { font-size: 32rpx; line-height: 1.4; }
.conn-text { display: flex; flex-direction: column; flex: 1; }
.conn-title { font-size: 26rpx; font-weight: 600; color: #cf1322; }
.conn-sub { font-size: 22rpx; color: #92504e; margin-top: 4rpx; line-height: 1.4; }
.header { text-align: center; padding: 40rpx 0 30rpx; }
.title { display: block; font-size: 48rpx; font-weight: 700; color: #667eea; }
.subtitle { display: block; font-size: 26rpx; color: #999; margin-top: 8rpx; }
.label { display: block; font-size: 30rpx; font-weight: 600; color: #333; margin-bottom: 20rpx; }
.option-grid { display: flex; flex-wrap: wrap; gap: 16rpx; }
.option-item { flex: 1; min-width: 120rpx; padding: 20rpx 12rpx; border: 2rpx solid #e0e0e0; border-radius: 12rpx; text-align: center; font-size: 26rpx; }
.option-item.active { border-color: #667eea; background: #f0f0ff; color: #667eea; font-weight: 600; }
.tech-tag { padding: 12rpx 24rpx; border: 2rpx solid #e0e0e0; border-radius: 30rpx; font-size: 24rpx; }
.tech-tag.active { border-color: #667eea; background: #667eea; color: #fff; }
.start-btn { margin-top: 40rpx; margin-bottom: 40rpx; font-size: 36rpx; padding: 28rpx 0; }
</style>
