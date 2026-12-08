<template>
  <text class="md-inline">
    <template v-for="(n, i) in nodes" :key="i">
      <text v-if="n.type === 'text'">{{ n.text }}</text>
      <text v-else-if="n.type === 'strong'" class="md-strong"><MdInline :nodes="n.nodes" /></text>
      <text v-else-if="n.type === 'em'" class="md-em"><MdInline :nodes="n.nodes" /></text>
      <text v-else-if="n.type === 'del'" class="md-del"><MdInline :nodes="n.nodes" /></text>
      <text v-else-if="n.type === 'code'" class="md-code-inline">{{ n.text }}</text>
      <text v-else-if="n.type === 'link'" class="md-link" @tap="openLink(n.href)"><MdInline :nodes="n.nodes" /></text>
      <text v-else-if="n.type === 'br'">\n</text>
      <!-- inline image: WeChat <text> can't nest <image>, show as labeled link -->
      <text v-else-if="n.type === 'img'" class="md-link" @tap="openLink(n.src)">{{ n.alt || '图片' }}</text>
      <text v-else>{{ n.text || '' }}</text>
    </template>
  </text>
</template>

<script setup>
// Self-referential via filename (MdInline) — supported in uni-app Vue3.
const props = defineProps({
  nodes: { type: Array, default: () => [] },
})
function openLink(href) {
  if (href) uni.setClipboardData({ data: href, showToast: true })
}
</script>

<style scoped>
.md-inline { font-size: inherit; color: inherit; line-height: inherit; }
.md-strong { font-weight: 700; color: #1f2329; }
.md-em { font-style: italic; }
.md-del { text-decoration: line-through; color: #999; }
.md-code-inline {
  background: #f5f5f5; color: #c7254e; padding: 2rpx 8rpx; border-radius: 6rpx;
  font-size: 24rpx; font-family: monospace;
}
.md-link { color: #0366d6; }
</style>
