<template>
  <view class="container">
    <view class="search-bar">
      <input v-model="query" class="search-input" placeholder="搜索知识点..." confirm-type="search" @confirm="handleSearch" />
      <button class="search-btn" @tap="handleSearch">搜索</button>
    </view>
    <scroll-view scroll-x class="domain-scroll">
      <view v-for="d in domains" :key="d.id" :class="['d-tag', selectedDomain === d.id && 'active']" @tap="selectDomain(d.id)">
        <text>{{ d.name }}</text>
      </view>
    </scroll-view>
    <view v-if="loading" class="center-msg"><text>搜索中...</text></view>
    <view v-else-if="results.length">
      <view v-for="(item, i) in results" :key="i" class="card result-item" @tap="openDetail(item)">
        <view class="r-header">
          <text class="r-title">{{ item.title || '知识点' }}</text>
          <view class="r-meta">
            <text class="r-score">{{ Math.round(item.score * 100) }}%</text>
            <text class="r-expand">查看文档</text>
          </view>
        </view>
        <text class="r-text">{{ item.text }}</text>
        <text class="r-source" v-if="item.source">📄 {{ item.source }}</text>
      </view>
    </view>
    <view v-else-if="searched" class="center-msg">
      <text style="font-size: 32rpx; color: #333;">没有找到相关知识点</text>
      <text style="font-size: 26rpx; color: #999; margin-top: 8rpx;">换个关键词试试</text>
    </view>
    <view v-else class="center-msg">
      <text style="font-size: 64rpx;">🧠</text>
      <text style="font-size: 32rpx; color: #333; margin-top: 16rpx;">知识库搜索</text>
      <text style="font-size: 26rpx; color: #999; margin-top: 8rpx;">输入关键词，如"Redis持久化"、"JVM垃圾回收"</text>
    </view>
  </view>
</template>

<script setup>
import { ref } from 'vue'
import { searchKnowledge } from '../../api/interview.js'
const query = ref(''); const selectedDomain = ref('')
const results = ref([]); const loading = ref(false); const searched = ref(false)
const domains = [
  { id: '', name: '全部' }, { id: '01-language-runtime', name: '语言运行时' },
  { id: '02-framework', name: '框架' }, { id: '03-data-middleware', name: '数据中间件' },
  { id: '04-infrastructure', name: '基础设施' }, { id: '05-architecture', name: '架构设计' },
  { id: '06-quality-security', name: '质量安全' }, { id: '10-ai-ml', name: 'AI/ML' },
]
function selectDomain(id) { selectedDomain.value = id; if (query.value.trim()) handleSearch() }
function openDetail(item) {
  if (!item.source) return
  uni.navigateTo({ url: '/pages/knowledge/detail?source=' + encodeURIComponent(item.source) + '&title=' + encodeURIComponent(item.title || '') })
}
async function handleSearch() {
  const q = query.value.trim(); if (!q) return
  loading.value = true; searched.value = true
  try { const res = await searchKnowledge(q, 10, selectedDomain.value); results.value = res.results || [] }
  catch (e) { results.value = [] } finally { loading.value = false }
}
</script>

<style scoped>
.search-bar { display: flex; gap: 16rpx; margin-bottom: 20rpx; }
.search-input { flex: 1; padding: 16rpx 24rpx; background: #fff; border: 2rpx solid #e0e0e0; border-radius: 12rpx; font-size: 28rpx; }
.search-btn { padding: 16rpx 32rpx; background: #4a90d9; color: #fff; border: none; border-radius: 12rpx; font-size: 28rpx; }
.domain-scroll { white-space: nowrap; margin-bottom: 24rpx; }
.d-tag { display: inline-block; padding: 10rpx 24rpx; margin-right: 12rpx; border: 2rpx solid #e0e0e0; border-radius: 30rpx; font-size: 24rpx; color: #666; }
.d-tag.active { border-color: #4a90d9; background: #4a90d9; color: #fff; }
.center-msg { display: flex; flex-direction: column; align-items: center; padding: 80rpx 0; }
.result-item { padding: 24rpx; }
.r-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12rpx; }
.r-title { font-size: 28rpx; font-weight: 600; color: #333; flex: 1; }
.r-score { font-size: 22rpx; color: #4a90d9; background: #e6f0ff; padding: 4rpx 12rpx; border-radius: 8rpx; }
.r-meta { display: flex; gap: 8rpx; align-items: center; }
.r-expand { font-size: 22rpx; color: #4a90d9; padding: 4rpx 8rpx; }
.r-text { display: block; font-size: 26rpx; line-height: 1.6; color: #555; overflow: hidden; text-overflow: ellipsis; display: -webkit-box; -webkit-line-clamp: 4; -webkit-box-orient: vertical; }
.r-text.expanded { display: block; -webkit-line-clamp: unset; overflow: visible; }
.r-source { display: block; font-size: 20rpx; color: #bbb; margin-top: 12rpx; }
</style>
