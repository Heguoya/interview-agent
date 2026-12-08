<template>
  <div class="voice-input">
    <div class="voice-controls">
      <button
        @click="toggleRecording"
        :class="['voice-button', { recording: isRecording, busy: isBusy }]"
        :disabled="!mediaRecorderSupported || isBusy"
      >
        <span v-if="isRecording" class="recording-indicator"></span>
        <span v-else class="mic-icon">🎤</span>
        {{ buttonLabel }}
      </button>

      <label class="stream-toggle" :title="streaming ? '边说边出字(实时转写)' : '录完整段再识别'">
        <input type="checkbox" v-model="streaming" :disabled="isRecording" />
        实时流式转写
      </label>

      <div v-if="statusText" class="status-text">{{ statusText }}</div>
    </div>

    <div v-if="!mediaRecorderSupported" class="voice-warning">
      ⚠️ 当前浏览器不支持录音功能，请使用最新版 Chrome、Edge 或 Safari
    </div>

    <div v-if="errorText" class="voice-error">{{ errorText }}</div>

    <div v-if="liveText" class="live-box">
      <span class="live-label">{{ isRecording ? '实时转写中…' : (isBusy ? '识别中…' : '转写结果') }}</span>
      <p class="live-text">{{ liveText }}</p>
    </div>

    <div class="voice-tips">
      <p v-if="streaming">
        💡 提示：已开启实时流式转写，说话时会边说边出字；停止后自动提交最终文本（后端 ASR）。
      </p>
      <p v-else>
        💡 提示：点击按钮开始说话，松开/再次点击停止后自动识别为文字（后端 ASR）。
      </p>
    </div>
  </div>
</template>

<script>
import api from '../api/request'
import { authState } from '../store/auth'

export default {
  name: 'VoiceInput',
  data() {
    return {
      isRecording: false,
      isBusy: false,            // 录音后上传/识别中
      mediaRecorderSupported: false,
      mediaStream: null,
      mediaRecorder: null,
      chunks: [],
      statusText: '',
      errorText: '',
      recordingStartTime: 0,
      // —— 实时流式转写相关 ——
      streaming: true,          // 默认开启实时流式;可在录音前用复选框切换
      ws: null,
      wsConnected: false,
      liveText: '',             // 实时/最终转写文本
      pendingChunks: [],        // WS 未连上前暂存的分片
      _finalTimer: null,
    }
  },
  computed: {
    buttonLabel() {
      if (this.isRecording) return '停止录音'
      if (this.isBusy) return '识别中...'
      return '语音输入'
    },
  },
  mounted() {
    this.mediaRecorderSupported = !!(
      navigator.mediaDevices &&
      typeof navigator.mediaDevices.getUserMedia === 'function' &&
      typeof window.MediaRecorder !== 'undefined'
    )
  },
  beforeUnmount() {
    this._cleanupStream()
    this._stopStream()
  },
  methods: {
    async toggleRecording() {
      this.errorText = ''
      if (this.isRecording) {
        this._stopRecording()
      } else {
        await this._startRecording()
      }
    },

    async _startRecording() {
      if (!this.mediaRecorderSupported) {
        this.errorText = '浏览器不支持录音'
        this.$emit('error', this.errorText)
        return
      }
      try {
        this.mediaStream = await navigator.mediaDevices.getUserMedia({ audio: true })
      } catch (e) {
        this.errorText = '麦克风权限被拒绝，请在浏览器允许访问麦克风'
        this.$emit('error', this.errorText)
        return
      }

      const options = {}
      if (window.MediaRecorder && MediaRecorder.isTypeSupported('audio/webm')) {
        options.mimeType = 'audio/webm'
      }
      this.mediaRecorder = new MediaRecorder(this.mediaStream, options)
      this.chunks = []
      this.pendingChunks = []
      this.liveText = ''

      this.mediaRecorder.ondataavailable = (e) => {
        if (e.data && e.data.size > 0) {
          this.chunks.push(e.data)
          // 流式模式:实时把分片推到后端做 interim 解码
          if (this.streaming) this._sendChunk(e.data)
        }
      }
      this.mediaRecorder.onstop = () => this._onStop()
      this.mediaRecorder.onerror = () => {
        this.errorText = '录音出错，请重试'
        this.$emit('error', this.errorText)
        this._cleanupStream()
        this._reset()
      }

      // 流式用 1s 分片(持续推送);非流式用 100ms(仅保证有数据产出)
      if (this.streaming) this._openWs()
      this.mediaRecorder.start(this.streaming ? 1000 : 100)
      this.recordingStartTime = Date.now()
      this.isRecording = true
      this.statusText = '正在聆听，再次点击停止'
    },

    _stopRecording() {
      if (this.mediaRecorder && this.mediaRecorder.state !== 'inactive') {
        this.mediaRecorder.stop()
      }
      this.isRecording = false
    },

    async _onStop() {
      // 先停掉麦克风(录音已结束);WS 仍保持以接收 final
      this._stopStream()
      const durationMs = Date.now() - this.recordingStartTime
      const blob = new Blob(this.chunks, {
        type: this.mediaRecorder ? (this.mediaRecorder.mimeType || 'audio/webm') : 'audio/webm',
      })

      // 流式 & WS 仍连着:发 end 信号,等后端回 final(再做提交/降级)
      if (this.streaming && this.ws && this.ws.readyState === WebSocket.OPEN) {
        this.isBusy = true
        this.statusText = '识别中...'
        try {
          this.ws.send(JSON.stringify({ type: 'end' }))
        } catch (e) {
          this._fallbackUpload(blob)
          return
        }
        // 兜底:15s 内没收到 final 就降级到整段上传
        this._finalTimer = setTimeout(() => {
          if (this.ws) this._fallbackUpload(blob)
        }, 15000)
        return
      }

      // 非流式 / 已降级:整段上传
      this.chunks = []
      if (!blob || blob.size === 0) {
        if (durationMs < 600) {
          this.errorText = '录音时间太短，请说完再点停止（至少说 1 秒）'
        } else {
          this.errorText = '未捕获到音频，请检查麦克风权限后重试'
        }
        this.$emit('error', this.errorText)
        this._reset()
        return
      }
      await this._upload(blob)
    },

    async _upload(blob) {
      this.isBusy = true
      this.statusText = '识别中...'
      try {
        const fd = new FormData()
        fd.append('file', blob, 'recording.webm')
        const resp = await api.post('/voice/asr', fd, {
          headers: { 'Content-Type': 'multipart/form-data' },
        })
        const text = (resp.data && resp.data.text ? resp.data.text : '').trim()
        if (!text) {
          this.errorText = '未识别到文字，请重试或手动输入'
          this.$emit('error', this.errorText)
        } else {
          this.liveText = text
          this.$emit('transcript', text)
          this.statusText = ''
        }
      } catch (e) {
        const detail = e.response?.data?.detail || e.message || '网络错误'
        this.errorText = `语音识别失败: ${detail}`
        this.$emit('error', this.errorText)
      } finally {
        this.isBusy = false
        if (!this.errorText) this.statusText = ''
        this._reset()
      }
    },

    // —— 流式 WS 相关 ——
    _openWs() {
      const proto = location.protocol === 'https:' ? 'wss:' : 'ws:'
      const token = authState.token || ''
      const cid = (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : String(Date.now())
      const url = `${proto}//${location.host}/ws/asr/${cid}?token=${encodeURIComponent(token)}`
      try {
        this.ws = new WebSocket(url)
      } catch (e) {
        this.ws = null
        return
      }
      this.ws.onopen = () => {
        this.wsConnected = true
        this._flushPending()
      }
      this.ws.onmessage = (ev) => this._onWsMessage(ev)
      this.ws.onclose = () => { this.wsConnected = false }
      this.ws.onerror = () => { this.wsConnected = false }
    },

    _sendChunk(blob) {
      if (!blob || blob.size === 0) return
      if (this.ws && this.ws.readyState === WebSocket.OPEN) {
        blob.arrayBuffer()
          .then((ab) => { try { this.ws.send(ab) } catch (e) { /* ignore */ } })
          .catch(() => {})
      } else {
        this.pendingChunks.push(blob)
      }
    },

    _flushPending() {
      const pend = this.pendingChunks
      this.pendingChunks = []
      for (const b of pend) this._sendChunk(b)
    },

    _onWsMessage(ev) {
      let data
      try { data = JSON.parse(ev.data) } catch (e) { return }
      const t = data.type
      if (t === 'connected') {
        // no-op
      } else if (t === 'partial') {
        this.liveText = data.text || ''
      } else if (t === 'final') {
        this._onFinal(data.text || '')
      } else if (t === 'error') {
        // 后端 ASR 失败,降级为整段上传(把已累积分片合成)
        const blob = new Blob(this.chunks, {
          type: this.mediaRecorder ? (this.mediaRecorder.mimeType || 'audio/webm') : 'audio/webm',
        })
        this._fallbackUpload(blob)
      } else if (t === 'cancelled') {
        this._cleanupStream()
        this._reset()
      }
    },

    _onFinal(text) {
      clearTimeout(this._finalTimer)
      this.liveText = text
      this._cleanupStream()
      if (!text) {
        this.errorText = '未识别到文字，请重试或手动输入'
        this.$emit('error', this.errorText)
        this._reset()
        this.isBusy = false
        return
      }
      this.$emit('transcript', text)
      this.statusText = ''
      this.isBusy = false
      this._reset()
    },

    _fallbackUpload(blob) {
      clearTimeout(this._finalTimer)
      this._cleanupStream()
      this.chunks = []
      if (!blob || blob.size === 0) {
        this.errorText = '未捕获到音频，请检查麦克风权限后重试'
        this.$emit('error', this.errorText)
        this._reset()
        this.isBusy = false
        return
      }
      this._upload(blob)
    },

    _cleanupStream() {
      clearTimeout(this._finalTimer)
      if (this.ws) {
        try { this.ws.close() } catch (e) { /* ignore */ }
        this.ws = null
      }
      this.wsConnected = false
      this.pendingChunks = []
    },

    _stopStream() {
      if (this.mediaStream) {
        this.mediaStream.getTracks().forEach((t) => t.stop())
        this.mediaStream = null
      }
    },

    _reset() {
      this.mediaRecorder = null
      this.isRecording = false
    },
  },
}
</script>

<style scoped>
.voice-input {
  margin-top: 15px;
}

.voice-controls {
  display: flex;
  align-items: center;
  gap: 15px;
  flex-wrap: wrap;
}

.stream-toggle {
  font-size: 0.85rem;
  color: #555;
  display: flex;
  align-items: center;
  gap: 5px;
  cursor: pointer;
  user-select: none;
}

.voice-button {
  padding: 12px 20px;
  background: #f5f5f5;
  border: 2px solid #e0e0e0;
  border-radius: 10px;
  cursor: pointer;
  font-size: 1rem;
  display: flex;
  align-items: center;
  gap: 8px;
  transition: all 0.2s;
}

.voice-button:hover:not(:disabled) {
  background: #e8e8e8;
}

.voice-button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.voice-button.recording {
  background: linear-gradient(135deg, #f44336 0%, #d32f2f 100%);
  color: white;
  border-color: #d32f2f;
}

.voice-button.busy {
  background: #667eea;
  color: white;
  border-color: #667eea;
}

.recording-indicator {
  width: 12px;
  height: 12px;
  background: white;
  border-radius: 50%;
  animation: pulse 1s infinite;
}

@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.5; }
}

.mic-icon {
  font-size: 1.2rem;
}

.status-text {
  color: #667eea;
  font-size: 0.9rem;
}

.voice-warning,
.voice-error {
  padding: 10px 15px;
  border-radius: 8px;
  margin-top: 10px;
  font-size: 0.9rem;
}

.voice-warning {
  background: #fff3e0;
  color: #e65100;
}

.voice-error {
  background: #ffebee;
  color: #c62828;
}

.live-box {
  margin-top: 12px;
  padding: 12px 14px;
  background: #f7f8ff;
  border: 1px solid #e0e3ff;
  border-radius: 10px;
}

.live-label {
  display: inline-block;
  font-size: 0.75rem;
  color: #667eea;
  background: #e8eaff;
  padding: 2px 8px;
  border-radius: 999px;
  margin-bottom: 6px;
}

.live-text {
  margin: 0;
  font-size: 0.95rem;
  line-height: 1.6;
  color: #222;
  white-space: pre-wrap;
  word-break: break-word;
}

.voice-tips {
  margin-top: 10px;
}

.voice-tips p {
  color: #666;
  font-size: 0.9rem;
}
</style>
