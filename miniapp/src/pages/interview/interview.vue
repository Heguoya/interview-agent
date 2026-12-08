<template>
  <view class="container">
    <!-- 降级/免费提示条 -->
    <view class="upgrade-banner" v-if="store.downgraded">
      <text class="upgrade-text">{{ store.quotaReason || '当前为免费模式，AI 评估需升级会员' }}</text>
      <navigator url="/pages/membership/membership" class="upgrade-link" hover-class="none">升级 Pro ›</navigator>
    </view>

    <view class="progress-bar"><view class="progress-fill" :style="{ width: store.progress + '%' }"></view></view>
    <view class="progress-text">
      <text>第 {{ store.currentIndex + 1 }} / {{ store.questions.length }} 题</text>
      <text class="cat-tag">{{ store.currentQuestion?.category || '' }}</text>
    </view>

    <!-- Connection status -->
    <view class="conn-tip" v-if="store.wsConnected">
      <text class="conn-dot"></text>
      <text class="conn-label">实时连接</text>
    </view>

    <view class="card q-card" v-if="store.currentQuestion">
      <view class="q-header">
        <text class="q-idx">Q{{ store.currentIndex + 1 }}</text>
        <text :class="['diff-tag', 'diff-' + (store.currentQuestion.difficulty || 'medium')]">
          {{ { easy: '基础', medium: '中等', hard: '困难' }[store.currentQuestion.difficulty || 'medium'] }}
        </text>
      </view>
      <text class="q-text">{{ store.currentQuestion.question }}</text>
    </view>
    <view class="card">
      <text class="label">你的回答</text>
      <view class="voice-area">
        <textarea v-model="answer" class="answer-input" placeholder="请输入你的回答，或点击下方麦克风语音输入..." :maxlength="-1" :auto-height="true" />
        <view class="voice-row">
          <text class="char-count">{{ answer.length }} 字</text>
          <button
            :class="['voice-btn', recording && 'recording']"
            @touchstart="startRecord"
            @touchend="stopRecord"
            @touchcancel="stopRecord"
          >
            <text v-if="!recording">🎤 按住说话</text>
            <text v-else>🔴 录音中，松开发送</text>
          </button>
        </view>
      </view>
    </view>
    <!-- Follow-up question -->
    <view class="card followup-card" v-if="lastResult && lastResult.followUp">
      <view class="fb-section">
        <text class="fb-label">追问</text>
        <text class="fb-text followup-text">{{ lastResult.followUp }}</text>
      </view>
    </view>
    <view class="card result-card" v-if="lastResult">
      <view class="score-row">
        <text class="score-label">评分</text>
        <text :class="['score-val', scoreClass]">{{ lastResult.score }}</text>
        <text class="grade-text">{{ lastResult.grade }}</text>
      </view>
      <view class="fb-section" v-if="lastResult.feedback">
        <text class="fb-label">面试官点评</text>
        <text class="fb-text">{{ lastResult.feedback }}</text>
      </view>
      <view class="fb-section" v-if="lastResult.referenceAnswer">
        <text class="fb-label">参考要点</text>
        <text class="fb-text">{{ lastResult.referenceAnswer }}</text>
      </view>
    </view>
    <view style="margin-top: 30rpx; margin-bottom: 40rpx;">
      <button v-if="!lastResult" class="btn-primary" :disabled="!answer.trim() || store.loading" @tap="handleSubmit">
        <text v-if="!store.loading">提交答案</text><text v-else>AI 评估中...</text>
      </button>
      <button v-if="lastResult && !store.isComplete" class="btn-primary" @tap="handleNext">下一题</button>
      <button v-if="store.isComplete" class="btn-primary" @tap="handleFinish">查看面试报告</button>
    </view>
  </view>
</template>

<script setup>
import { ref, computed } from 'vue'
import { onLoad, onUnload } from '@dcloudio/uni-app'
import { useInterviewStore } from '../../stores/interview.js'
import { http } from '../../api/request.js'

const store = useInterviewStore()
const answer = ref('')
const lastResult = ref(null)
const recording = ref(false)

// ── WebSocket ──
let _wsConnected = false
let _lastSubmitResolve = null
let _lastSubmitTimeout = null

function _onWSMessage(res) {
  try {
    const data = JSON.parse(res.data)
    // Log non-critical messages quietly
    if (data.type === 'connected') {
      _wsConnected = true
      return
    }
    // For submit_answer result, resolve the pending promise
    if (_lastSubmitResolve && (data.type === 'evaluation' || data.type === 'interview_complete')) {
      clearTimeout(_lastSubmitTimeout)
      _lastSubmitResolve(data)
      _lastSubmitResolve = null
      _lastSubmitTimeout = null
    }
  } catch (e) { console.warn('WS parse error:', e) }
}

onLoad(() => {
  if (!store.interviewId) return
  // Connect WS
  store.connectWebSocket().then(() => {
    // Register message handler
    uni.onSocketMessage(_onWSMessage)
    // Send start_interview to create the orchestrator session if needed
    // (Orchestrator will use existing session from HTTP start)
  }).catch(err => {
    console.warn('WS connect failed, using HTTP:', err)
  })
})

onUnload(() => {
  store.disconnectWebSocket()
})

// ── Voice Recording → Backend ASR ──
let recorderManager = null

function initRecorder() {
  if (!recorderManager) {
    recorderManager = uni.getRecorderManager()
    recorderManager.onStop((res) => {
      recording.value = false
      if (res.tempFilePath) {
        speechToText(res.tempFilePath)
      }
    })
    recorderManager.onError(() => {
      recording.value = false
      uni.showToast({ title: '录音失败，请重试', icon: 'none' })
    })
  }
}

function speechToText(filePath) {
  uni.showLoading({ title: '语音识别中...' })
  // Primary path: backend ASR (/api/voice/asr). Works on all platforms.
  http.upload('/api/voice/asr', filePath).then(data => {
    uni.hideLoading()
    const text = data && data.text ? String(data.text).trim() : ''
    if (text && !text.startsWith('[')) {
      answer.value = answer.value ? answer.value + '\n' + text : text
    } else {
      uni.showToast({ title: '识别结果为空，请手动输入', icon: 'none' })
    }
  }).catch(() => {
    uni.hideLoading()
    uni.showToast({ title: '语音识别失败，请手动输入', icon: 'none' })
  })
}

function startRecord() {
  initRecorder()
  recording.value = true
  recorderManager.start({
    duration: 60000,
    sampleRate: 16000,
    numberOfChannels: 1,
    encodeBitRate: 48000,
    format: 'wav',
  })
}

function stopRecord() {
  if (recorderManager && recording.value) {
    recorderManager.stop()
  }
}

// ── Submit ──
const scoreClass = computed(() => {
  const s = lastResult.value?.score || 0
  return s >= 85 ? 'gA' : s >= 70 ? 'gB' : s >= 60 ? 'gC' : 'gD'
})

async function handleSubmit() {
  if (!answer.value.trim()) return
  store.loading = true
  try {
    if (store.wsConnected) {
      // WebSocket path: send WS, then wait for response via _onWSMessage
      const result = await new Promise((resolve, reject) => {
        _lastSubmitResolve = resolve
        _lastSubmitTimeout = setTimeout(() => {
          _lastSubmitResolve = null
          reject(new Error('WS 响应超时'))
        }, 30000)
        store.wsSubmit(answer.value).catch(e => {
          clearTimeout(_lastSubmitTimeout)
          _lastSubmitResolve = null
          reject(e)
        })
      })
      store._pushRecord(result)
      lastResult.value = {
        score: result.score || result.total_score || 0,
        grade: result.grade || '',
        feedback: result.feedback || '',
        referenceAnswer: result.reference_answer || '',
        followUp: result.follow_up_question || '',
      }
    } else {
      // HTTP fallback
      const r = await store.submit(answer.value)
      if (r) {
        lastResult.value = {
          score: r.score || r.total_score || 0,
          grade: r.grade || '',
          feedback: r.feedback || '',
          referenceAnswer: r.reference_answer || '',
          followUp: r.follow_up_question || '',
        }
      }
    }
  } catch (e) {
    console.error('submit error:', e)
    uni.showToast({ title: '提交失败，请重试', icon: 'none' })
  } finally {
    store.loading = false
  }
}

function handleNext() { answer.value = ''; lastResult.value = null }

async function handleFinish() {
  if (store.interviewId) {
    try {
      const { getSummary } = await import('../../api/interview.js')
      const summary = await getSummary(store.interviewId)
      store.summary = summary
    } catch (e) { console.error(e) }
  }
  uni.redirectTo({ url: '/pages/result/result' })
}
</script>

<style scoped>
.upgrade-banner {
  display: flex; align-items: center; gap: 12rpx;
  background: #fff7e6; border: 2rpx solid #ffd591;
  padding: 14rpx 16rpx; border-radius: 12rpx; margin-bottom: 16rpx;
}
.upgrade-text { flex: 1; font-size: 24rpx; color: #873800; }
.upgrade-link {
  padding: 6rpx 20rpx;
  background: linear-gradient(135deg, #667eea, #764ba2);
  color: #fff; border-radius: 20rpx;
  font-size: 22rpx; font-weight: 700;
  text-decoration: none;
}
.progress-bar { height: 8rpx; background: #e0e0e0; border-radius: 4rpx; margin-bottom: 16rpx; }
.progress-fill { height: 100%; background: linear-gradient(90deg, #4a90d9, #52c41a); border-radius: 4rpx; transition: width 0.3s; }
.progress-text { display: flex; justify-content: space-between; font-size: 24rpx; color: #999; margin-bottom: 16rpx; }
.conn-tip { display: flex; align-items: center; gap: 8rpx; margin-bottom: 16rpx; }
.conn-dot { width: 10rpx; height: 10rpx; background: #52c41a; border-radius: 50%; }
.conn-label { font-size: 22rpx; color: #52c41a; }
.cat-tag { background: #e6f0ff; color: #4a90d9; padding: 4rpx 16rpx; border-radius: 20rpx; font-size: 22rpx; }
.q-card { border-left: 8rpx solid #4a90d9; }
.q-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 20rpx; }
.q-idx { font-size: 32rpx; font-weight: 700; color: #4a90d9; }
.diff-tag { font-size: 22rpx; padding: 4rpx 16rpx; border-radius: 8rpx; }
.diff-easy { background: #f6ffed; color: #52c41a; }
.diff-medium { background: #fff7e6; color: #fa8c16; }
.diff-hard { background: #fff1f0; color: #f5222d; }
.q-text { font-size: 30rpx; line-height: 1.6; color: #333; }
.label { display: block; font-size: 28rpx; font-weight: 600; color: #333; margin-bottom: 16rpx; }
.answer-input { width: 100%; min-height: 200rpx; font-size: 28rpx; line-height: 1.6; padding: 16rpx; border: 2rpx solid #e0e0e0; border-radius: 12rpx; background: #fafafa; }
.char-count { display: block; text-align: right; font-size: 22rpx; color: #999; margin-top: 8rpx; }
.voice-area { display: flex; flex-direction: column; }
.voice-row { display: flex; justify-content: space-between; align-items: center; margin-top: 12rpx; }
.voice-btn { flex-shrink: 0; margin-left: 20rpx; padding: 12rpx 28rpx; background: #e6f0ff; color: #4a90d9; border: 2rpx solid #4a90d9; border-radius: 40rpx; font-size: 24rpx; font-weight: 600; }
.voice-btn.recording { background: #ff4d4f; color: #fff; border-color: #ff4d4f; animation: pulse 1s infinite; }
@keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.6; } }
.result-card { border-left: 8rpx solid #52c41a; }
.followup-card { border-left: 8rpx solid #fa8c16; background: #fffbe6; }
.followup-text { color: #d46b08; }
.score-row { display: flex; align-items: center; margin-bottom: 16rpx; }
.score-label { font-size: 28rpx; color: #666; margin-right: 16rpx; }
.score-val { font-size: 48rpx; font-weight: 700; margin-right: 12rpx; }
.gA { color: #52c41a; } .gB { color: #1890ff; } .gC { color: #fa8c16; } .gD { color: #f5222d; }
.grade-text { font-size: 28rpx; font-weight: 600; color: #666; }
.fb-section { margin-top: 16rpx; padding-top: 16rpx; border-top: 1rpx solid #f0f0f0; }
.fb-label { display: block; font-size: 24rpx; font-weight: 600; color: #4a90d9; margin-bottom: 8rpx; }
.fb-text { font-size: 26rpx; line-height: 1.6; color: #555; }
</style>
