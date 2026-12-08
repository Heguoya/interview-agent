<template>
  <view class="container">
    <view v-if="loading && !records.length" class="center-msg"><text>加载中...</text></view>
    <view v-else-if="!records.length" class="center-msg">
      <text style="font-size: 64rpx;">📝</text>
      <text style="font-size: 32rpx; color: #333; margin-top: 16rpx;">还没有面试记录</text>
      <text style="font-size: 26rpx; color: #999; margin-top: 8rpx;">去首页开始第一次面试吧</text>
    </view>
    <view v-else>
      <view v-for="item in records" :key="item.interview_id" class="card history-item" @tap="viewDetail(item)">
        <view class="h-header">
          <text class="h-pos">{{ item.position || '技术面试' }}</text>
          <text :class="['h-grade', 'grade-' + gradeOf(item.average_score)]">{{ gradeLabel(item.average_score) }}</text>
        </view>
        <view class="h-meta">
          <text class="h-tag">{{ item.level }}</text>
          <text class="h-tag">{{ item.total_questions }} 题</text>
          <text class="h-tag" v-if="item.tech_stack && item.tech_stack.length">{{ item.tech_stack.slice(0, 3).join(', ') }}</text>
        </view>
        <view class="h-footer">
          <text :class="['h-score', 'sc-' + gradeOf(item.average_score)]">{{ item.average_score }} 分</text>
          <text class="h-date">{{ formatDate(item.started_at) }}</text>
        </view>
      </view>
      <!-- Load more -->
      <view class="load-more" v-if="hasMore">
        <button class="btn-more" :disabled="loadingMore" @tap="loadMoreRecords">
          {{ loadingMore ? '加载中...' : '加载更多' }}
        </button>
      </view>
      <view class="load-more" v-else-if="records.length > 0">
        <text class="no-more">— 已加载全部记录 —</text>
      </view>
    </view>
  </view>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { onPullDownRefresh } from '@dcloudio/uni-app'
import { getHistory } from '../../api/interview.js'

const records = ref([])
const loading = ref(true)
const loadingMore = ref(false)
const offset = ref(0)
const limit = 20
const total = ref(0)

const hasMore = ref(false)

async function fetchHistory(reset = false) {
  if (reset) {
    offset.value = 0
    records.value = []
    loading.value = true
  } else {
    loadingMore.value = true
  }
  try {
    const res = await getHistory(limit, offset.value)
    const items = res.items || []
    if (reset) {
      records.value = items
    } else {
      records.value = [...records.value, ...items]
    }
    total.value = res.total || 0
    offset.value += items.length
    hasMore.value = offset.value < total.value
  } catch (e) {
    console.error(e)
    uni.showToast({ title: '加载失败', icon: 'none' })
  } finally {
    loading.value = false
    loadingMore.value = false
    // Stop pull-to-refresh animation
    uni.stopPullDownRefresh()
  }
}

function loadMoreRecords() {
  if (loadingMore.value || !hasMore.value) return
  fetchHistory(false)
}

function viewDetail(item) {
  // Navigate to result page with history detail
  uni.navigateTo({
    url: `/pages/result/result?from=history&id=${item.interview_id}`
  })
}

// Pull-to-refresh
onPullDownRefresh(() => {
  fetchHistory(true)
})

onMounted(() => {
  fetchHistory(true)
})

function gradeOf(s) { return s >= 85 ? 'A' : s >= 70 ? 'B' : s >= 60 ? 'C' : 'D' }
function gradeLabel(s) { return { A: '优秀', B: '良好', C: '基础', D: '需加强' }[gradeOf(s)] }
function formatDate(d) {
  if (!d) return ''
  try {
    const dt = new Date(d)
    return `${dt.getFullYear()}/${dt.getMonth() + 1}/${dt.getDate()} ${String(dt.getHours()).padStart(2, '0')}:${String(dt.getMinutes()).padStart(2, '0')}`
  } catch { return d }
}
</script>

<style scoped>
.center-msg { display: flex; flex-direction: column; align-items: center; padding: 100rpx 0; }
.history-item { padding: 24rpx 30rpx; }
.h-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 16rpx; }
.h-pos { font-size: 30rpx; font-weight: 600; color: #333; }
.h-grade { font-size: 24rpx; padding: 4rpx 16rpx; border-radius: 8rpx; }
.grade-A { background: #f6ffed; color: #52c41a; } .grade-B { background: #e6f7ff; color: #1890ff; }
.grade-C { background: #fff7e6; color: #fa8c16; } .grade-D { background: #fff1f0; color: #f5222d; }
.h-meta { display: flex; gap: 16rpx; margin-bottom: 16rpx; flex-wrap: wrap; }
.h-tag { font-size: 22rpx; color: #999; background: #f5f5f5; padding: 4rpx 12rpx; border-radius: 6rpx; }
.h-footer { display: flex; justify-content: space-between; align-items: center; }
.h-score { font-size: 36rpx; font-weight: 700; }
.sc-A { color: #52c41a; } .sc-B { color: #1890ff; } .sc-C { color: #fa8c16; } .sc-D { color: #f5222d; }
.h-date { font-size: 24rpx; color: #999; }
.load-more { display: flex; justify-content: center; padding: 30rpx 0 60rpx; }
.btn-more { font-size: 26rpx; color: #667eea; background: #f0f0ff; border-radius: 30rpx; padding: 12rpx 40rpx; border: none; }
.btn-more[disabled] { opacity: 0.5; }
.no-more { font-size: 24rpx; color: #ccc; }
</style>
