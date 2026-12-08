<template>
  <view class="webview-wrap">
    <web-view v-if="src" :src="src"></web-view>
  </view>
</template>

<script setup>
import { ref } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
const src = ref('')
onLoad((options) => {
  if (options && options.src) src.value = decodeURIComponent(options.src)
})
</script>

<style scoped>
.webview-wrap { width: 100%; height: 100vh; }
</style>
