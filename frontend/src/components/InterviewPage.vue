<template>
  <div class="interview-page pc-fade-up">
    <!-- 面试配置阶段 -->
    <div v-if="interviewState === 'config'" class="config-section">
      <div class="config-hero">
        <h2 class="pc-title">开始模拟面试</h2>
        <p class="pc-subtitle">选择岗位与方向，AI 将为你量身出题并深度评估</p>
      </div>

      <!-- 降级/免费提示条 -->
      <div v-if="downgraded" class="pc-banner">
        <span class="banner-icon">💡</span>
        <span class="pc-banner-text">{{ quotaReason || '当前为免费规则评分模式，AI 深度评估需升级会员' }}</span>
        <a href="/#/membership" class="pc-banner-link">升级 Pro</a>
      </div>

      <div class="config-form">
        <div class="form-group">
          <label>目标职位</label>
          <select v-model="config.position" class="pc-select">
            <option value="Java Developer">Java Developer</option>
            <option value="Python Developer">Python Developer</option>
            <option value="Frontend Developer">Frontend Developer</option>
            <option value="Architect">Architect</option>
          </select>
        </div>

        <div class="form-group">
          <label>目标级别</label>
          <select v-model="config.level" class="pc-select">
            <option value="P5">P5 - 初级工程师</option>
            <option value="P6">P6 - 中级工程师</option>
            <option value="P7">P7 - 高级工程师</option>
            <option value="Staff">Staff - 技术专家</option>
          </select>
        </div>

        <div class="form-group">
          <label>技术栈</label>
          <div class="tech-stack-options">
            <label v-for="tech in allTechStacks" :key="tech" class="checkbox-label">
              <input type="checkbox" v-model="config.techStack" :value="tech"> {{ tech }}
            </label>
          </div>
        </div>

        <div class="form-group">
          <label>问题数量</label>
          <select v-model="config.questionCount" class="pc-select">
            <option :value="3">3 题</option>
            <option :value="5">5 题</option>
            <option :value="7">7 题</option>
            <option :value="10">10 题</option>
          </select>
        </div>

        <!-- 知识来源 + 我的资料（普通模式可自定义 RAG 输入） -->
        <div class="form-group material-group">
          <label>知识来源</label>
          <div class="source-options">
            <label class="pc-radio">
              <input type="radio" v-model="config.knowledgeSource" value="rag_only"> 仅用语料库
            </label>
            <label class="pc-radio">
              <input type="radio" v-model="config.knowledgeSource" value="my_material"> 仅用我的资料
            </label>
            <label class="pc-radio">
              <input type="radio" v-model="config.knowledgeSource" value="both"> 两者结合
            </label>
          </div>

          <transition name="pc-fade">
            <div v-if="config.knowledgeSource !== 'rag_only'" class="material-box">
              <label>我的资料（可粘贴岗位 JD / 简历 / 项目备注）</label>
              <textarea
                v-model="config.userMaterial"
                placeholder="例如：应聘某厂后端，3 年 Java，做过秒杀系统与消息队列，熟悉 Redis、Kafka、分布式事务……"
                rows="4"
                maxlength="5000"
                class="pc-textarea"
              ></textarea>
              <p class="pc-hint">面试官会围绕你提供的内容量身出题。</p>
            </div>
          </transition>
        </div>

        <button @click="startInterview" class="pc-btn-primary pc-btn-block" :disabled="config.techStack.length === 0">开始面试</button>
      </div>
    </div>

    <!-- 面试进行阶段 -->
    <div v-if="interviewState === 'ongoing'" class="interview-section">
      <!-- 进度条 -->
      <div class="pc-card pc-card-pad" style="padding-bottom: 22px;">
        <div class="pc-progress-head">
          <span>问题 {{ currentQuestionIndex + 1 }} / {{ totalQuestions }}</span>
          <div class="pc-row" style="gap: 8px;">
            <span class="pc-badge pc-badge-indigo">{{ currentQuestion?.category }}</span>
            <span :class="['pc-badge',
              currentQuestion?.difficulty === 'easy' ? 'pc-badge-easy' :
              currentQuestion?.difficulty === 'medium' ? 'pc-badge-medium' : 'pc-badge-hard']">
              {{ currentQuestion?.difficulty }}
            </span>
          </div>
        </div>
        <div class="pc-track"><i :style="{ width: progressPercent + '%' }"></i></div>
      </div>

      <!-- 问题展示 -->
      <div class="pc-card pc-card-pad">
        <div class="question-header">
          <h3>问题 {{ currentQuestionIndex + 1 }}</h3>
          <button
            v-if="currentQuestion?.question"
            class="tts-btn"
            :disabled="ttsPlaying"
            @click="playQuestionTts"
            title="朗读题目"
          >
            {{ ttsPlaying ? '🔊…' : '🔊 朗读' }}
          </button>
        </div>
        <p class="pc-question">{{ currentQuestion?.question }}</p>

        <!-- 答案输入 -->
        <div class="answer-section">
          <h4 class="pc-label" style="margin-bottom: 12px;">你的回答</h4>
          <textarea
            v-model="currentAnswer"
            placeholder="请输入你的回答..."
            rows="6"
            class="pc-textarea"
          ></textarea>

          <VoiceInput @transcript="onVoiceTranscript" @error="onVoiceError" />

          <div class="action-buttons">
            <button @click="submitAnswer" class="pc-btn-primary" :disabled="!currentAnswer">提交答案</button>
            <button @click="skipQuestion" class="pc-btn-ghost">跳过此题</button>
          </div>
        </div>

        <!-- 评估结果 -->
        <div v-if="evaluationResult" class="pc-eval">
          <div class="pc-eval-head">
            <span class="pc-eval-title">第 {{ answeredQuestionNumber }} 题 · 评估结果</span>
            <div class="pc-score-block">
              <div class="score-circle" :class="evaluationResult.grade">
                <span class="score-number">{{ evaluationResult.score }}</span>
                <span class="score-grade">{{ evaluationResult.grade }}</span>
              </div>
            </div>
          </div>

          <!-- 降级/免费提示（由 submit_answer 返回） -->
          <div v-if="evaluationResult.downgraded" class="pc-upgrade-note">
            本次评估使用规则评分（免费版）。
            <a href="/#/membership">升级 Pro 解锁 AI 深度评估</a>
          </div>

          <div class="pc-fb-grid">
            <div class="pc-fb-card">
              <h4>💡 反馈</h4>
              <p>{{ evaluationResult.feedback }}</p>
            </div>
            <div class="pc-fb-card violet">
              <h4>📘 参考答案</h4>
              <p>{{ evaluationResult.reference_answer }}</p>
            </div>
          </div>

          <!-- 会员满分回答 -->
          <div v-if="evaluationResult.model_answer" class="pc-fullscore">
            <button class="pc-fs-head" @click="showFullScore = !showFullScore">
              <span class="pc-fs-badge">👑 会员专享</span>
              <span class="pc-fs-title">满分级别标准回答</span>
              <span class="pc-fs-toggle">{{ showFullScore ? '收起 ▲' : '展开 ▼' }}</span>
            </button>
            <div v-show="showFullScore" class="pc-fs-body">
              <p>{{ evaluationResult.model_answer }}</p>
            </div>
          </div>
          <div v-else class="pc-fs-upsell">
            👑 升级会员，解锁每题的「满分级别标准回答」，对照查漏补缺
          </div>

          <div class="pc-eval-action">
            <button @click="goNext" class="pc-btn-primary">
              {{ evaluationResult.has_next ? '收起评估' : '🏁 查看总结' }}
            </button>
          </div>
        </div>
      </div>
    </div>

    <!-- 面试结束阶段 -->
    <div v-if="interviewState === 'completed'" class="summary-section">
      <h2 class="pc-title" style="margin-bottom: 22px;">面试结束</h2>

      <div class="pc-card pc-card-pad">
        <div class="pc-summary-hero">
          <div class="score-circle large" :class="summary?.overall_grade">
            <span class="score-number">{{ summary?.total_score }}</span>
            <span class="score-grade">{{ summary?.overall_grade }}</span>
          </div>
          <div class="pc-hero-meta">
            <div class="pc-hero-grade-label">总体评级</div>
            <div class="pc-overall-grade" :style="{ color: gradeColor(summary?.overall_grade) }">{{ summary?.overall_grade }}</div>
            <p class="pc-hero-sub">综合得分</p>
          </div>
        </div>

        <h3 class="pc-section-title" style="margin-top: 30px;">📊 详细结果</h3>
        <div class="pc-detail-list">
          <div v-for="(result, index) in summary?.detailed_results" :key="index" class="pc-detail-item">
            <div class="pc-di-top">
              <div class="pc-di-q">
                <span class="pc-muted" style="font-size: 0.78rem;">问题 {{ index + 1 }}</span>
                <p style="margin-top: 4px;">{{ result.question }}</p>
              </div>
              <span class="pc-di-grade" :style="{ color: gradeColor(result.grade) }">{{ result.grade }}</span>
            </div>
            <div class="pc-row" style="gap: 12px;">
              <div class="pc-di-bar" style="flex: 1;"><i :style="{ width: (result.score || 0) + '%', background: gradeBar(result.grade) }"></i></div>
              <span class="pc-di-score" :style="{ color: gradeBar(result.grade) }">{{ result.score }}分</span>
            </div>
          </div>
        </div>

        <div v-if="summary?.recommendations?.length" style="margin-top: 30px;">
          <h3 class="pc-section-title">📚 改进建议</h3>
          <div class="pc-rec">
            <ul>
              <li v-for="(rec, index) in summary.recommendations" :key="index">{{ rec }}</li>
            </ul>
          </div>
        </div>

        <div class="pc-row" style="justify-content: center; margin-top: 32px;">
          <button @click="restartInterview" class="pc-btn-primary">🔄 重新开始</button>
        </div>
      </div>
    </div>

    <!-- 连接状态 -->
    <div class="pc-conn" :class="wsConnected ? 'on' : 'off'">
      {{ wsConnected ? 'WebSocket 已连接' : 'WebSocket 未连接' }}
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onUnmounted } from 'vue'
import VoiceInput from './VoiceInput.vue'
import api from '../api/request'
import { authState } from '../store/auth'

// ── State ──
const interviewState = ref('config') // config | ongoing | completed
const wsConnected = ref(false)
let ws = null
let wsReady = null      // Promise：WS 'connected' 时 resolve
let _pending = null     // 进行中的 WS 请求 { resolve, timeout }

const config = ref({
  position: 'Java Developer',
  level: 'P7',
  techStack: ['Java', 'JVM', 'Spring'],
  questionCount: 5,
  userMaterial: '',
  knowledgeSource: 'rag_only',
})

const currentQuestionIndex = ref(0)
const totalQuestions = ref(0)
const currentQuestion = ref(null)
const currentAnswer = ref('')
const evaluationResult = ref(null)
const showFullScore = ref(true)   // 会员满分回答默认展开
const summary = ref(null)
const interviewId = ref(null)
const downgraded = ref(false)
const quotaReason = ref('')
const ttsPlaying = ref(false)
let ttsAudio = null

const allTechStacks = [
  'Java', 'JVM', 'Spring', 'MyBatis', 'Python', 'Django',
  'JavaScript', 'Vue', 'React', 'Database', 'MySQL', 'Redis',
  'System Design', 'Network', 'Algorithm', 'Distributed',
  'Kafka', 'Docker',
]

const progressPercent = computed(() =>
  totalQuestions.value ? (currentQuestionIndex.value / totalQuestions.value) * 100 : 0,
)

// 当前评估结果对应的是第几题（后端已用 answered_question / question_index 修正错位）
const answeredQuestionNumber = computed(() => {
  const ev = evaluationResult.value
  if (!ev) return currentQuestionIndex.value + 1
  const idx = (ev.answered_question && ev.answered_question.index) ?? ev.question_index
  return (typeof idx === 'number' ? idx : currentQuestionIndex.value) + 1
})

// 评级配色（真实 CSS 色值）
function gradeColor(grade) {
  switch (grade) {
    case 'A': return '#059669'
    case 'B': return '#4d7c0f'
    case 'C': return '#b45309'
    case 'D': return '#c2410c'
    case 'F': return '#b91c1c'
    default: return '#8b85a8'
  }
}
function gradeBar(grade) {
  switch (grade) {
    case 'A': return '#22c55e'
    case 'B': return '#84cc16'
    case 'C': return '#f59e0b'
    case 'D': return '#f97316'
    case 'F': return '#ef4444'
    default: '#94a3b8'
  }
}

// ── WebSocket helpers ──
function connectWS() {
  // 返回一个 Promise，服务端发来 'connected' 消息时 resolve
  return new Promise((resolve, reject) => {
    if (!interviewId.value) { reject(new Error('面试未初始化')); return }
    const proto = location.protocol === 'https:' ? 'wss' : 'ws'
    const token = authState.token || ''
    const url = `${proto}://${location.host}/ws/interview/${interviewId.value}?token=${encodeURIComponent(token)}`
    ws = new WebSocket(url)
    const timeout = setTimeout(() => { if (ws && ws._reject) ws._reject(new Error('WebSocket 连接超时')) }, 8000)
    ws.onopen = () => clearTimeout(timeout)
    ws.onmessage = onWSMessage
    ws.onclose = () => { wsConnected.value = false; if (ws && ws._reject) ws._reject(new Error('WebSocket 连接已关闭')) }
    ws.onerror = () => { wsConnected.value = false; if (ws && ws._reject) ws._reject(new Error('WebSocket 连接错误')) }
    ws._resolve = resolve
    ws._reject = reject
  })
}

function onWSMessage(event) {
  let data
  try { data = JSON.parse(event.data) } catch (e) { console.warn('WS 消息解析失败:', e); return }
  if (data.type === 'connected') {
    wsConnected.value = true
    if (ws && ws._resolve) { clearTimeout(ws._timeout); ws._resolve(); ws._resolve = null; ws._reject = null }
    return
  }
  // 解析任意进行中的请求 Promise（submit_answer / get_summary 的回包）
  if (_pending) {
    const { resolve, timeout } = _pending
    _pending = null
    clearTimeout(timeout)
    resolve(data)
  }
}

function wsSend(type, payload = {}) {
  return new Promise((resolve, reject) => {
    if (!ws || ws.readyState !== WebSocket.OPEN) { reject(new Error('WebSocket 未连接')); return }
    _pending = {
      resolve,
      timeout: setTimeout(() => { _pending = null; reject(new Error('WS 响应超时')) }, 15000),
    }
    ws.send(JSON.stringify({ type, ...payload }))
  })
}

async function ensureWS() {
  // 若 WS 仍在建立中，等待其就绪
  if (wsConnected.value) return
  if (wsReady) { try { await wsReady } catch (e) { /* 失败由调用方降级 */ } }
}

// ── Interview flow ──
async function startInterview() {
  try {
    const resp = await api.post('/interview/start', {
      position: config.value.position,
      level: config.value.level,
      tech_stack: config.value.techStack,
      question_count: config.value.questionCount,
      user_material: config.value.userMaterial,
      knowledge_source: config.value.knowledgeSource,
    })
    const data = resp.data

    if (data.type === 'error') {
      alert(`启动失败: ${data.message}`)
      return
    }

    interviewId.value = data.interview_id
    totalQuestions.value = data.total_questions
    currentQuestion.value = data.current_question
    currentQuestionIndex.value = 0
    downgraded.value = data.downgraded || false
    quotaReason.value = data.quota_reason || ''
    interviewState.value = 'ongoing'

    // 建立实时 WebSocket 通道（提交答案 / 获取总结走 WS）
    wsReady = connectWS().catch((err) => {
      console.warn('WebSocket 连接失败，将降级为 HTTP:', err)
      wsConnected.value = false
    })
  } catch (e) {
    console.error('开始面试失败:', e)
    const detail = e.response?.data?.detail || e.message
    alert('面试启动失败: ' + detail)
  }
}

async function submitAnswer() {
  if (!currentAnswer.value.trim()) return

  // 优先走 WebSocket 实时通道
  try {
    await ensureWS()
    if (ws && ws.readyState === WebSocket.OPEN) {
      const data = await wsSend('submit_answer', { answer: currentAnswer.value })
      if (data.type === 'error') { alert(`提交失败: ${data.message}`); return }
      evaluationResult.value = data
      showFullScore.value = true
      advanceAfterSubmit(data)
      return
    }
  } catch (e) {
    console.warn('WS 提交失败，降级为 HTTP:', e)
  }

  // 降级：HTTP 提交
  try {
    const resp = await api.post(`/interview/${interviewId.value}/answer`, {
      answer: currentAnswer.value,
    })
    const data = resp.data
    if (data.type === 'error') { alert(`提交失败: ${data.message}`); return }
    evaluationResult.value = data
    showFullScore.value = true
    advanceAfterSubmit(data)
  } catch (e) {
    console.error('提交答案失败:', e)
    const detail = e.response?.data?.detail || e.message
    alert('提交答案失败: ' + detail)
  }
}

function advanceAfterSubmit(data) {
  if (data.has_next) {
    currentQuestion.value = data.next_question
    currentQuestionIndex.value = data.next_question.index
    currentAnswer.value = ''
  } else {
    fetchSummary()
  }
}

async function goNext() {
  const data = evaluationResult.value
  if (!data) return
  evaluationResult.value = null
  // 提交时已自动翻到下一题，这里仅收起评估；最后一题则进入总结
  if (!data.has_next) {
    await fetchSummary()
  }
}

async function fetchSummary() {
  // 优先走 WebSocket 实时通道
  try {
    await ensureWS()
    if (ws && ws.readyState === WebSocket.OPEN) {
      const data = await wsSend('get_summary', {})
      summary.value = data.summary || data
      interviewState.value = 'completed'
      return
    }
  } catch (e) {
    console.warn('WS 获取总结失败，降级为 HTTP:', e)
  }

  // 降级：HTTP 获取总结
  try {
    const resp = await api.get(`/interview/${interviewId.value}/summary`)
    const data = resp.data
    summary.value = data.summary || data
    interviewState.value = 'completed'
  } catch (e) {
    console.error('获取总结失败:', e)
    const detail = e.response?.data?.detail || e.message
    alert('获取总结失败: ' + detail)
  }
}

function skipQuestion() {
  currentAnswer.value = '（跳过此题）'
  submitAnswer()
}

// ── TTS (Text-to-Speech) ──
async function playQuestionTts() {
  const text = currentQuestion.value?.question
  if (!text || ttsPlaying.value) return
  ttsPlaying.value = true
  try {
    const resp = await api.post('/voice/tts', { text }, { responseType: 'blob' })
    const blob = resp.data
    const url = URL.createObjectURL(blob)
    if (ttsAudio) { ttsAudio.pause(); ttsAudio = null }
    ttsAudio = new Audio(url)
    ttsAudio.onended = () => { ttsPlaying.value = false; URL.revokeObjectURL(url) }
    ttsAudio.onerror = () => { ttsPlaying.value = false; URL.revokeObjectURL(url) }
    ttsAudio.play().catch(() => { ttsPlaying.value = false })
  } catch (e) {
    console.error('TTS 失败:', e)
    ttsPlaying.value = false
  }
}

// ── Voice (SpeechRecognition) ──
function onVoiceTranscript(text) {
  currentAnswer.value += text
}

function onVoiceError(err) {
  console.error('语音识别错误:', err)
  alert('语音识别失败: ' + err)
}

// ── Reset ──
function restartInterview() {
  interviewState.value = 'config'
  interviewId.value = null
  currentQuestionIndex.value = 0
  totalQuestions.value = 0
  currentQuestion.value = null
  currentAnswer.value = ''
  evaluationResult.value = null
  summary.value = null
  downgraded.value = false
  quotaReason.value = ''
  ttsPlaying.value = false
  // 重置资料输入，避免下次面试带入旧内容
  config.value.userMaterial = ''
  config.value.knowledgeSource = 'rag_only'
  if (ttsAudio) { ttsAudio.pause(); ttsAudio = null }
  if (ws) {
    ws.close()
    ws = null
  }
  wsConnected.value = false
  wsReady = null
  _pending = null
}

onUnmounted(() => {
  if (ws) { ws.close(); ws = null }
})
</script>

<style scoped>
.interview-page { max-width: 820px; margin: 0 auto; position: relative; z-index: 1; }
.interview-section { display: flex; flex-direction: column; gap: 18px; }

/* 配置阶段 */
.config-section { background: var(--glass); backdrop-filter: blur(22px) saturate(140%); -webkit-backdrop-filter: blur(22px) saturate(140%); border: 1px solid var(--glass-border); border-radius: var(--radius); box-shadow: var(--shadow-md); padding: 34px; }
.config-hero { text-align: center; margin-bottom: 26px; }
.config-form { display: flex; flex-direction: column; gap: 20px; }
.form-group { display: flex; flex-direction: column; gap: 8px; }
.form-group label { font-weight: 700; color: var(--ink-soft); font-size: 0.85rem; letter-spacing: 0.02em; }
.tech-stack-options { display: flex; gap: 14px; flex-wrap: wrap; }
.checkbox-label { display: flex; align-items: center; gap: 8px; cursor: pointer; color: var(--ink-soft); font-weight: 500; font-size: 0.92rem; }
.checkbox-label input { width: 18px; height: 18px; accent-color: var(--indigo); }

/* 问题展示头部 + 朗读 */
.question-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px; }
.question-header h3 { color: var(--indigo); margin: 0; font-size: 1.05rem; font-weight: 700; }
.tts-btn {
  padding: 7px 16px; border-radius: 999px; border: 1px solid var(--indigo);
  background: rgba(255, 255, 255, 0.6); color: var(--indigo); font-size: 0.82rem; font-weight: 600;
  cursor: pointer; transition: all 0.2s; white-space: nowrap;
}
.tts-btn:hover { background: var(--indigo); color: #fff; }
.tts-btn:disabled { opacity: 0.5; cursor: not-allowed; }

/* 答案操作 */
.answer-section .pc-label { margin-bottom: 12px; }
.action-buttons { display: flex; gap: 14px; margin-top: 16px; }

/* 评估操作右对齐 */
.pc-eval-action { display: flex; justify-content: flex-end; margin-top: 18px; }

/* 评分圆环（普通面试页用渐变实心圆） */
.score-circle {
  width: 100px; height: 100px; border-radius: 50%;
  display: flex; flex-direction: column; align-items: center; justify-content: center; color: #fff;
  box-shadow: 0 12px 26px -10px rgba(79, 70, 229, 0.4);
}
.score-circle.A { background: linear-gradient(135deg, #22c55e, #15803d); }
.score-circle.B { background: linear-gradient(135deg, #84cc16, #4d7c0f); }
.score-circle.C { background: linear-gradient(135deg, #f59e0b, #d97706); }
.score-circle.D { background: linear-gradient(135deg, #fb923c, #ea580c); }
.score-circle.F { background: linear-gradient(135deg, #f87171, #dc2626); }
.score-number { font-size: 2rem; font-weight: 800; line-height: 1; }
.score-grade { font-size: 1.1rem; font-weight: 700; margin-top: 2px; }
.score-circle.large { width: 150px; height: 150px; }
.score-circle.large .score-number { font-size: 3rem; }
.score-circle.large .score-grade { font-size: 1.4rem; }

/* 知识来源 / 我的资料 */
.material-group { background: rgba(248, 247, 255, 0.7); border: 1px solid var(--line); border-radius: var(--radius-sm); padding: 18px; }
.source-options { display: flex; gap: 18px; flex-wrap: wrap; margin-top: 4px; }

/* 移动端微调 */
@media (max-width: 640px) {
  .config-section { padding: 22px; }
  .config-form { gap: 18px; }
}
</style>
