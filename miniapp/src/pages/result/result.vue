<template>
  <view class="container">
    <view class="score-hero card">
      <text class="total-score">{{ store.averageScore }}</text>
      <text class="score-sub">总分</text>
      <text :class="['grade-badge', 'g-' + gradeClass]">{{ gradeLabel }}</text>
      <text class="meta">{{ store.position }} | {{ store.level }} | {{ store.records.length }} 题</text>
    </view>

    <!-- Summary section -->
    <view class="card" v-if="store.summary">
      <text class="section-title">面试总结</text>
      <text class="summary-text" v-if="store.summary.overall_evaluation">{{ store.summary.overall_evaluation }}</text>
      <view v-if="store.summary.weaknesses && store.summary.weaknesses.length" class="weakness-section">
        <text class="weak-label">待提升方向</text>
        <text class="weak-item" v-for="(w, i) in store.summary.weaknesses" :key="i">• {{ w }}</text>
      </view>
    </view>

    <view class="card" v-if="store.records.length">
      <text class="section-title">逐题详情</text>
      <view v-for="(r, i) in store.records" :key="i" class="detail-item">
        <view class="detail-header">
          <text class="d-idx">Q{{ i + 1 }}</text>
          <text :class="['d-score', scoreColor(r.score)]">{{ r.score }}分</text>
          <text class="d-grade">{{ r.grade }}</text>
        </view>
        <text class="d-question">{{ r.question }}</text>
        <text class="d-feedback" v-if="r.feedback">{{ r.feedback }}</text>
      </view>
    </view>
    <view class="action-row">
      <button class="btn-primary" @tap="goHome">再来一场</button>
      <button class="btn-secondary" @tap="shareResult">分享结果</button>
    </view>
  </view>
</template>

<script setup>
import { computed } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import { useInterviewStore } from '../../stores/interview.js'
import { getSummary, getHistoryDetail } from '../../api/interview.js'

const store = useInterviewStore()
const gradeClass = computed(() => { const s = store.averageScore; return s >= 85 ? 'A' : s >= 70 ? 'B' : s >= 60 ? 'C' : 'D' })
const gradeLabel = computed(() => ({ A: '优秀', B: '良好', C: '基础', D: '需加强' }[gradeClass.value]))

function scoreColor(s) { return s >= 85 ? 'cA' : s >= 70 ? 'cB' : s >= 60 ? 'cC' : 'cD' }

function goHome() { store.reset(); uni.switchTab({ url: '/pages/index/index' }) }

function shareResult() {
  const text = `【AI面试教练】面试报告\n` +
    `岗位: ${store.position} | 级别: ${store.level}\n` +
    `总分: ${store.averageScore}分 (${gradeLabel.value})\n` +
    `题数: ${store.records.length}\n\n` +
    store.records.map((r, i) => `Q${i + 1}: ${r.score}分 ${r.grade}`).join('\n')

  // #ifdef MP-WEIXIN
  uni.showActionSheet({
    itemList: ['分享到微信好友', '复制到剪贴板'],
    success(res) {
      if (res.tapIndex === 0) {
        // WeChat share — use forward API
        uni.share({
          provider: 'weixin',
          scene: 'WXSceneSession',
          type: 0,
          title: `我的面试报告 - ${store.averageScore}分`,
          summary: text,
          success() { uni.showToast({ title: '分享成功', icon: 'success' }) },
          fail() { uni.showToast({ title: '分享取消', icon: 'none' }) },
        })
      } else {
        uni.setClipboardData({ data: text })
      }
    }
  })
  // #endif

  // #ifdef H5 || APP-PLUS
  uni.setClipboardData({
    data: text,
    success() { uni.showToast({ title: '已复制到剪贴板', icon: 'success' }) },
  })
  // #endif
}

// Load history detail if navigated from history page
onLoad(async (options) => {
  if (options?.from === 'history' && options?.id) {
    try {
      const res = await getHistoryDetail(options.id)
      if (res && res.summary) {
        store.summary = res.summary
      }
    } catch (e) { console.error(e) }
  }
})
</script>

<style scoped>
.score-hero { text-align: center; padding: 50rpx 30rpx; background: linear-gradient(135deg, #667eea, #764ba2); color: #fff; }
.total-score { display: block; font-size: 96rpx; font-weight: 700; }
.score-sub { display: block; font-size: 28rpx; opacity: 0.8; }
.grade-badge { display: inline-block; margin-top: 16rpx; padding: 8rpx 32rpx; border-radius: 30rpx; font-size: 28rpx; font-weight: 600; }
.g-A { background: rgba(82,196,26,0.3); } .g-B { background: rgba(24,144,255,0.3); }
.g-C { background: rgba(250,140,22,0.3); } .g-D { background: rgba(245,34,45,0.3); }
.meta { display: block; margin-top: 16rpx; font-size: 24rpx; opacity: 0.7; }
.section-title { display: block; font-size: 30rpx; font-weight: 700; color: #333; margin-bottom: 20rpx; }
.summary-text { display: block; font-size: 28rpx; line-height: 1.8; color: #555; margin-bottom: 16rpx; }
.weakness-section { margin-top: 16rpx; padding-top: 16rpx; border-top: 2rpx solid #f0f0f0; }
.weak-label { display: block; font-size: 26rpx; font-weight: 600; color: #fa8c16; margin-bottom: 8rpx; }
.weak-item { display: block; font-size: 26rpx; color: #666; line-height: 1.6; }
.detail-item { padding: 20rpx 0; border-bottom: 1rpx solid #f0f0f0; }
.detail-item:last-child { border-bottom: none; }
.detail-header { display: flex; align-items: center; margin-bottom: 8rpx; }
.d-idx { font-weight: 700; color: #667eea; margin-right: 16rpx; }
.d-score { font-weight: 700; font-size: 32rpx; margin-right: 8rpx; }
.d-grade { font-size: 22rpx; color: #999; }
.d-question { display: block; font-size: 26rpx; color: #333; line-height: 1.5; margin-bottom: 8rpx; }
.d-feedback { display: block; font-size: 24rpx; color: #999; line-height: 1.5; }
.cA { color: #52c41a; } .cB { color: #1890ff; } .cC { color: #fa8c16; } .cD { color: #f5222d; }
.action-row { display: flex; gap: 20rpx; margin-top: 30rpx; margin-bottom: 40rpx; padding: 0 20rpx; }
.action-row .btn-primary { flex: 1; }
.btn-secondary { flex: 1; height: 88rpx; background: #fff; border: 2rpx solid #667eea; border-radius: 44rpx; color: #667eea; font-size: 30rpx; font-weight: 600; line-height: 88rpx; }
</style>
