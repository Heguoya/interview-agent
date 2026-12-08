<template>
  <view class="login-page">
    <!-- Logo & Title -->
    <view class="header">
      <image class="logo" src="/static/logo.png" mode="aspectFit" />
      <text class="app-name">AI面试教练</text>
      <text class="app-desc">AI驱动的模拟面试平台</text>
    </view>

    <!-- WeChat Quick Login (only in WeChat environment) -->
    <!-- #ifdef MP-WEIXIN -->
    <view class="section">
      <button class="btn-primary btn-wechat" @click="wxLogin">
        微信一键登录
      </button>
    </view>
    <view class="divider">
      <view class="divider-line"></view>
      <text class="divider-text">或</text>
      <view class="divider-line"></view>
    </view>
    <!-- #endif -->

    <!-- Guest mode (skip login) -->
    <view class="section">
      <button class="btn-link" @click="guestLogin">跳过登录（游客模式）</button>
    </view>
  </view>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { http } from '@/api/request.js'

const isDev = ref(true)

onMounted(() => {
  // Check if already logged in
  const token = uni.getStorageSync('token')
  if (token) {
    navigateToHome()
  }
})

// ── WeChat Login ──
function wxLogin() {
  // #ifdef MP-WEIXIN
  uni.login({
    provider: 'weixin',
    success(res) {
      http.post('/api/auth/wx-login', { code: res.code }).then(data => {
        uni.setStorageSync('token', data.token)
        uni.setStorageSync('userInfo', { authType: 'wechat', openid: data.openid })
        uni.showToast({ title: '登录成功', icon: 'success' })
        navigateToHome()
      }).catch(err => {
        uni.showToast({ title: '登录失败', icon: 'none' })
      })
    },
    fail() {
      uni.showToast({ title: '微信登录失败', icon: 'none' })
    }
  })
  // #endif

  // #ifdef H5 || APP-PLUS
  uni.showToast({ title: '请在微信中使用此功能', icon: 'none' })
  // #endif
}

// ── Guest Login ──
function guestLogin() {
  uni.setStorageSync('isGuest', true)
  uni.showToast({ title: '已进入游客模式', icon: 'none' })
  navigateToHome()
}

function navigateToHome() {
  uni.switchTab({ url: '/pages/index/index' })
}
</script>

<style scoped>
.login-page {
  min-height: 100vh;
  background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
  padding: 60rpx 40rpx;
  display: flex;
  flex-direction: column;
  align-items: center;
}

.header {
  display: flex;
  flex-direction: column;
  align-items: center;
  margin-top: 80rpx;
  margin-bottom: 60rpx;
}

.logo {
  width: 160rpx;
  height: 160rpx;
  border-radius: 30rpx;
  margin-bottom: 20rpx;
}

.app-name {
  font-size: 44rpx;
  font-weight: bold;
  color: #fff;
}

.app-desc {
  font-size: 28rpx;
  color: rgba(255, 255, 255, 0.8);
  margin-top: 10rpx;
}

.section {
  width: 100%;
  max-width: 600rpx;
}

.btn-primary {
  width: 100%;
  height: 96rpx;
  background: linear-gradient(135deg, #43e97b 0%, #38f9d7 100%);
  border-radius: 48rpx;
  color: #fff;
  font-size: 32rpx;
  font-weight: bold;
  border: none;
  line-height: 96rpx;
  margin-top: 10rpx;
}

.btn-wechat {
  background: #07c160;
}

.divider {
  display: flex;
  align-items: center;
  width: 100%;
  max-width: 600rpx;
  margin: 40rpx 0;
}

.divider-line {
  flex: 1;
  height: 1rpx;
  background: rgba(255, 255, 255, 0.3);
}

.divider-text {
  padding: 0 30rpx;
  color: rgba(255, 255, 255, 0.6);
  font-size: 26rpx;
}

.btn-link {
  width: 100%;
  background: none;
  border: none;
  color: rgba(255, 255, 255, 0.8);
  font-size: 28rpx;
  text-align: center;
  line-height: 80rpx;
}
</style>
