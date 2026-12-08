<template>
  <view class="container">
    <view class="loading" v-if="loading"><text>加载中...</text></view>
    <view v-else-if="error" class="center-msg"><text>{{ error }}</text></view>
    <scroll-view v-else scroll-y class="doc-scroll">
      <view class="doc-header">
        <text class="doc-title">{{ title }}</text>
        <text class="doc-source">{{ source }}</text>
      </view>
      <view class="doc-body">
        <MdContent :blocks="blocks" />
      </view>
    </scroll-view>
  </view>
</template>

<script setup>
import { ref } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import { getDocument } from '../../api/interview.js'
import { parseMarkdown } from '../../utils/markdown.js'
import MdContent from '../../components/md/MdContent.vue'

const source = ref('')
const title = ref('')
const blocks = ref([])
const loading = ref(true)
const error = ref('')

// Read source from query params
onLoad((options) => {
  if (options && options.source) {
    source.value = decodeURIComponent(options.source)
    title.value = decodeURIComponent(options.title || source.value.split('/').pop().replace('.md', ''))
    loadDoc()
  }
})

async function loadDoc() {
  loading.value = true
  try {
    const res = await getDocument(source.value)
    if (res && res.content) {
      blocks.value = parseMarkdown(res.content)
    } else {
      error.value = '文档为空'
    }
  } catch (e) {
    error.value = '加载失败'
  }
  loading.value = false
}
</script>

<style scoped>
.loading, .center-msg { display: flex; justify-content: center; padding: 80rpx 0; font-size: 28rpx; color: #999; }
.doc-scroll { height: 100vh; padding: 20rpx 0; }
.doc-header { padding: 20rpx 30rpx; border-bottom: 2rpx solid #f0f0f0; margin-bottom: 20rpx; }
.doc-title { display: block; font-size: 36rpx; font-weight: 700; color: #333; margin-bottom: 8rpx; }
.doc-source { font-size: 22rpx; color: #bbb; }
.doc-body { padding: 0 30rpx 40rpx; }
</style>
