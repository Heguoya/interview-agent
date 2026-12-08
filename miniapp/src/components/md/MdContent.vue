<template>
  <view class="md-root">
    <template v-for="(b, i) in blocks" :key="i">
      <text v-if="b.type === 'heading'" :class="'md-h md-h' + b.level"><MdInline :nodes="b.nodes" /></text>
      <view v-else-if="b.type === 'paragraph'" class="md-p"><MdInline :nodes="b.nodes" /></view>
      <view v-else-if="b.type === 'code' && b.lang === 'mermaid'" class="md-mermaid" @tap="openMermaid(b.text)">
        <view class="md-mermaid-head">
          <text class="md-mermaid-icon">📊</text>
          <text class="md-mermaid-title">Mermaid 图表</text>
          <text class="md-mermaid-go">点击查看 ›</text>
        </view>
        <text class="md-mermaid-src">{{ b.text }}</text>
      </view>
      <view v-else-if="b.type === 'code'" class="md-pre">
        <text v-if="b.lang" class="md-pre-lang">{{ b.lang }}</text>
        <text class="md-codeblock" user-select>{{ b.text }}</text>
      </view>
      <view v-else-if="b.type === 'blockquote'" class="md-quote">
        <MdContent :blocks="b.blocks" />
      </view>
      <view v-else-if="b.type === 'list'" :class="b.ordered ? 'md-ol' : 'md-ul'">
        <view v-for="(it, j) in b.items" :key="j" class="md-li">
          <text class="md-marker">{{ b.ordered ? (j + 1) + '.' : '•' }}</text>
          <view class="md-li-body">
            <MdInline :nodes="it.nodes" />
            <MdContent v-if="it.children" :blocks="[it.children]" />
          </view>
        </view>
      </view>
      <view v-else-if="b.type === 'table'" class="md-table">
        <view class="md-thead">
          <view class="md-tr">
            <view v-for="(h, hi) in b.headers" :key="hi" class="md-th" :style="alignStyle(b.aligns[hi])">
              <MdInline :nodes="h" />
            </view>
          </view>
        </view>
        <view class="md-tbody">
          <view v-for="(row, ri) in b.rows" :key="ri" class="md-tr">
            <view v-for="(cell, ci) in row" :key="ci" class="md-td" :style="alignStyle(b.aligns[ci])">
              <MdInline :nodes="cell" />
            </view>
          </view>
        </view>
      </view>
      <view v-else-if="b.type === 'hr'" class="md-hr" />
      <image v-else-if="b.type === 'image'" :src="b.src" mode="widthFix" class="md-img" />
    </template>
  </view>
</template>

<script setup>
// Self-referential via filename (MdContent) for nested lists/blockquotes.
import MdInline from './MdInline.vue'
import { getBaseUrl } from '../../api/request.js'

const props = defineProps({
  blocks: { type: Array, default: () => [] },
})
function alignStyle(a) {
  return a ? 'text-align:' + a + ';' : ''
}
// Mermaid can't run inside a mini-program; open a backend-hosted renderer
// (served at /static/mermaid.html, renders the source with mermaid.js) in a
// web-view. Requires "不校验合法域名/web-view" enabled in DevTools (or the
// backend domain whitelisted as a web-view business domain in production).
function openMermaid(src) {
  const url = getBaseUrl().replace(/\/$/, '') + '/static/mermaid.html?code=' + encodeURIComponent(src)
  uni.navigateTo({ url: '/pages/webview/webview?src=' + encodeURIComponent(url) })
}
</script>

<style scoped>
.md-root { font-size: 28rpx; line-height: 1.7; color: #333; }
.md-h { display: block; font-weight: 700; color: #1f2329; margin: 24rpx 0 12rpx; }
.md-h1 { font-size: 42rpx; }
.md-h2 { font-size: 38rpx; border-bottom: 2rpx solid #eee; padding-bottom: 10rpx; }
.md-h3 { font-size: 34rpx; }
.md-h4 { font-size: 30rpx; }
.md-h5 { font-size: 28rpx; }
.md-h6 { font-size: 26rpx; color: #666; }
.md-p { margin: 12rpx 0; }
.md-quote {
  border-left: 6rpx solid #dfe2e5; padding: 4rpx 20rpx; color: #6a737d;
  background: #fafbfc; margin: 12rpx 0; border-radius: 0 8rpx 8rpx 0;
}
.md-pre {
  background: #282c34; color: #abb2bf; padding: 16rpx 20rpx; border-radius: 12rpx;
  margin: 12rpx 0;
}
.md-pre-lang {
  display: block; font-size: 20rpx; color: #7f8c9a; margin-bottom: 8rpx; letter-spacing: 1rpx;
}
.md-codeblock { font-size: 24rpx; font-family: monospace; white-space: pre-wrap; word-break: break-all; }
.md-mermaid {
  border: 2rpx solid #d6e4ff; background: #f5f9ff; border-radius: 12rpx;
  padding: 16rpx 20rpx; margin: 12rpx 0;
}
.md-mermaid-head { display: flex; flex-direction: row; align-items: center; }
.md-mermaid-icon { font-size: 30rpx; margin-right: 10rpx; }
.md-mermaid-title { font-weight: 700; color: #2b5fd9; font-size: 28rpx; flex: 1; }
.md-mermaid-go { color: #2b5fd9; font-size: 24rpx; }
.md-mermaid-src {
  display: block; margin-top: 10rpx; font-size: 22rpx; color: #5b6b86;
  font-family: monospace; white-space: pre-wrap; word-break: break-all;
  max-height: 200rpx; overflow: hidden;
}
.md-ul, .md-ol { margin: 12rpx 0; padding-left: 40rpx; }
.md-li { display: flex; flex-direction: row; margin: 6rpx 0; }
.md-marker { width: 36rpx; flex-shrink: 0; color: #888; }
.md-li-body { flex: 1; }
.md-table {
  width: 100%; border: 2rpx solid #dfe2e5; margin: 12rpx 0; font-size: 24rpx;
  border-radius: 8rpx; overflow: hidden;
}
.md-thead { background: #f6f8fa; }
.md-tr { display: flex; flex-direction: row; border-bottom: 2rpx solid #dfe2e5; }
.md-tr:last-child { border-bottom: none; }
.md-th, .md-td {
  flex: 1; padding: 10rpx 14rpx; border-right: 2rpx solid #dfe2e5; word-break: break-all;
}
.md-th:last-child, .md-td:last-child { border-right: none; }
.md-th { font-weight: 700; color: #1f2329; }
.md-hr { border: none; border-top: 2rpx solid #e1e4e8; margin: 24rpx 0; }
.md-img { width: 100%; margin: 12rpx 0; border-radius: 12rpx; }
</style>
