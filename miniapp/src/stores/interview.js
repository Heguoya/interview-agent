import { defineStore } from 'pinia'
import { startInterview, submitAnswer, getSummary } from '../api/interview.js'
import { getBaseUrl } from '../api/request.js'

export const useInterviewStore = defineStore('interview', {
  state: () => ({
    position: 'Java Developer', level: 'P6',
    techStack: ['Java'], questionCount: 5,
    interviewId: '', questions: [], currentIndex: 0, status: 'idle',
    records: [], summary: null, loading: false,
    wsConnected: false,
    downgraded: false,
    quotaReason: '',
  }),
  getters: {
    currentQuestion: (s) => s.currentIndex < s.questions.length ? s.questions[s.currentIndex] : null,
    progress: (s) => s.questions.length ? Math.round((s.currentIndex / s.questions.length) * 100) : 0,
    isComplete: (s) => s.currentIndex >= s.questions.length,
    averageScore: (s) => {
      if (!s.records.length) return 0
      return Math.round(s.records.reduce((sum, r) => sum + (r.score || 0), 0) / s.records.length)
    },
  },
  actions: {
    async start() {
      this.loading = true
      try {
        const res = await startInterview({
          position: this.position, level: this.level,
          tech_stack: this.techStack, question_count: this.questionCount,
        })
        this.interviewId = res.interview_id
        this.questions = res.questions || []
        this.currentIndex = 0; this.records = []; this.summary = null
        this.status = 'in_progress'
        this.downgraded = res.downgraded || false
        this.quotaReason = res.quota_reason || ''
        return res
      } finally { this.loading = false }
    },
    async submit(answer) {
      /* HTTP-based submit (fallback when WS unavailable) */
      if (!this.interviewId) return null
      this.loading = true
      try {
        const res = await submitAnswer(this.interviewId, answer)
        this._pushRecord(res)
        return res
      } finally { this.loading = false }
    },
    /** Connect WebSocket for the current interview session.
     *  Returns a promise that resolves once the server confirms connection. */
    connectWebSocket() {
      if (this.wsConnected || !this.interviewId) return Promise.resolve()
      return new Promise((resolve, reject) => {
        const base = getBaseUrl().replace(/^http/, 'ws').replace(/\/+$/, '')
        const token = uni.getStorageSync('token') || ''
        const url = `${base}/api/ws/interview/${this.interviewId}?token=${token}`
        try {
          uni.connectSocket({ url, success: () => resolve(), fail: reject })
        } catch (e) { reject(e); return }
        // Wait for open
        const timeout = setTimeout(() => {
          reject(new Error('WebSocket 连接超时'))
        }, 8000)
        uni.onSocketOpen(() => {
          clearTimeout(timeout)
          this.wsConnected = true
          resolve()
        })
        uni.onSocketClose(() => { this.wsConnected = false })
        uni.onSocketError(() => { this.wsConnected = false })
      })
    },
    disconnectWebSocket() {
      try { uni.closeSocket() } catch (e) { /* ignore */ }
      this.wsConnected = false
    },
    /** Send message via WS. Returns immediately; response handled by page. */
    sendWS(type, payload = {}) {
      if (!this.wsConnected) throw new Error('WebSocket 未连接')
      return new Promise((resolve, reject) => {
        const timeout = setTimeout(() => reject(new Error('WS 发送超时')), 5000)
        uni.sendSocketMessage({
          data: JSON.stringify({ type, ...payload }),
          success: () => { clearTimeout(timeout); resolve() },
          fail: (e) => { clearTimeout(timeout); reject(e) },
        })
      })
    },
    /** Submit answer via WebSocket. Response handled by page listener. */
    wsSubmit(answer) {
      return this.sendWS('submit_answer', { answer })
    },
    _pushRecord(res) {
      this.records.push({
        questionIndex: this.currentIndex,
        question: this.questions[this.currentIndex]?.question || '',
        category: this.questions[this.currentIndex]?.category || '',
        score: res.score || res.total_score || 0,
        grade: res.grade || '', feedback: res.feedback || '',
        referenceAnswer: res.reference_answer || '',
        followUp: res.follow_up_question || '',
      })
      this.currentIndex++
      if (res.type === 'interview_complete' || this.isComplete) {
        this.status = 'completed'
        this.summary = res.summary || null
      }
    },
    reset() {
      this.disconnectWebSocket()
      this.interviewId = ''; this.questions = []; this.currentIndex = 0
      this.records = []; this.summary = null; this.status = 'idle'
      this.downgraded = false; this.quotaReason = ''
    },
  },
})
