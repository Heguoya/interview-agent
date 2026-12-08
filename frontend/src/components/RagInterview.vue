<template>
  <div class="pc-page">
    <!-- 轻量错误提示 -->
    <transition name="pc-toast">
      <div v-if="toast" class="pc-toast">{{ toast }}</div>
    </transition>

    <!-- Header -->
    <header class="pc-row pc-between pc-fade-up" style="margin-bottom: 22px;">
      <div class="pc-row" style="gap: 14px;">
        <div class="brand-logo">🧠</div>
        <div>
          <h1 class="pc-title" style="font-size: 1.5rem;">Agent RAG 面试系统</h1>
          <p class="pc-subtitle" style="margin-top: 2px;">基于知识库的智能面试助手</p>
        </div>
      </div>
      <div v-if="interviewState && interviewState.config" class="pc-row" style="gap: 8px;">
        <span class="pc-badge pc-badge-indigo">{{ interviewState.config.position }}</span>
        <span class="pc-badge pc-badge-violet">{{ interviewState.config.level }}</span>
      </div>
    </header>

    <!-- 配置阶段 -->
    <div v-if="!interviewState" class="pc-narrow">
      <div class="pc-card pc-card-pad pc-fade-up">
        <h2 class="pc-title pc-title-center">配置你的面试</h2>
        <p class="pc-subtitle pc-subtitle-center" style="margin-bottom: 30px;">选择目标岗位与方向，AI 将基于知识库生成针对性问题</p>

        <div class="pc-stack">
          <!-- 职位选择 -->
          <div>
            <label class="pc-label">目标职位</label>
            <div class="pc-grid pc-grid-3">
              <button
                v-for="pos in positions" :key="pos"
                @click="config.position = pos"
                :class="['pc-chip', config.position === pos && 'active']"
              >{{ pos }}</button>
            </div>
          </div>

          <!-- 级别选择 -->
          <div>
            <label class="pc-label">目标级别</label>
            <div class="pc-grid pc-grid-4">
              <button
                v-for="lv in levels" :key="lv.value"
                @click="config.level = lv.value"
                :class="['pc-chip', config.level === lv.value && 'active']"
              >
                <div class="pc-chip-main">{{ lv.value }}</div>
                <div class="pc-chip-sub">{{ lv.label }}</div>
              </button>
            </div>
          </div>

          <!-- 技术栈选择 -->
          <div>
            <label class="pc-label">技术栈（可多选）</label>
            <div class="pc-pills">
              <button
                v-for="tech in techStacks" :key="tech.value"
                @click="toggleTech(tech.value)"
                :class="['pc-pill', config.tech_stack.includes(tech.value) && 'active']"
              >{{ tech.label }}</button>
            </div>
          </div>

          <!-- 问题数量 -->
          <div>
            <div class="pc-between" style="margin-bottom: 12px;">
              <label class="pc-label" style="margin: 0;">问题数量</label>
              <span style="color: var(--indigo); font-weight: 700;">{{ config.question_count }} 题</span>
            </div>
            <input
              type="range"
              v-model.number="config.question_count"
              min="3" max="10"
              class="pc-range"
            />
            <div class="pc-row" style="justify-content: space-between; margin-top: 8px; font-size: 0.8rem; color: var(--muted);">
              <span>3</span><span>预计 {{ Math.round(config.question_count * 4) }} 分钟</span><span>10</span>
            </div>
          </div>

          <!-- 自定义题目（可选） -->
          <div>
            <label class="pc-label pc-row pc-between">
              <span>自定义面试题（可选）</span>
              <button type="button" :class="['pc-switch', useCustom && 'on']" @click="useCustom = !useCustom" :aria-pressed="useCustom">
                <i></i>
              </button>
            </label>
            <transition name="pc-fade">
              <div v-if="useCustom" class="pc-custom-q">
                <textarea
                  v-model="customQuestionsText"
                  class="pc-textarea"
                  style="height: 118px;"
                  placeholder="每行输入一道你想要的面试题目，例如：&#10;请讲讲你对 Redis 持久化机制的理解&#10;如何设计一个高并发的秒杀系统？&#10;&#10;AI 会优先使用你的题目，剩余名额由知识库补足（最多 30 道）"
                ></textarea>
                <p class="pc-subtitle" style="margin-top: 8px; font-size: 0.8rem;">
                  已输入 {{ customQuestionCount }} 道 · AI 优先使用你的题目，不足部分由知识库生成
                </p>
              </div>
            </transition>
          </div>

          <!-- 开始按钮 -->
          <button
            @click="startInterview"
            :disabled="config.tech_stack.length === 0 || startLoading"
            class="pc-btn-primary pc-btn-block pc-fade-up-2"
          >
            <svg v-if="startLoading" class="pc-spin" viewBox="0 0 24 24" fill="none" width="20" height="20">
              <circle class="op25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
              <path class="op75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.4 0 0 5.4 0 12h4z"></path>
            </svg>
            {{ startLoading ? '正在准备面试...' : '🚀 开始面试' }}
          </button>
          <p v-if="config.tech_stack.length === 0" class="pc-subtitle-center" style="color: #dc2626; font-size: 0.82rem;">请至少选择一个技术栈</p>
        </div>
      </div>
    </div>

    <!-- 面试进行中 -->
    <div v-else-if="interviewState.status === 'in_progress'" class="pc-page" style="max-width: 760px; padding: 0;">
      <div class="pc-card pc-fade-up">
        <!-- 进度条 + 计时 -->
        <div class="pc-card-pad" style="padding-bottom: 22px; border-bottom: 1px solid var(--line); background: rgba(248,247,255,0.5); border-radius: var(--radius) var(--radius) 0 0;">
          <div class="pc-progress-head">
            <span>问题进度</span>
            <span class="pc-strong">{{ currentQuestionIndex + 1 }} / {{ interviewState.questions.length }}</span>
          </div>
          <div class="pc-track"><i :style="{ width: `${((currentQuestionIndex + 1) / interviewState.questions.length) * 100}%` }"></i></div>
          <div class="pc-meta-row">
            <span>⏱ 本题 <b>{{ formatTime(questionElapsed) }}</b></span>
            <span>🕒 总用时 <b>{{ formatTime(totalElapsed) }}</b></span>
          </div>
        </div>

        <!-- 问题展示 -->
        <div class="pc-card-pad">
          <div class="pc-qmeta">
            <span class="pc-badge pc-badge-indigo">{{ currentQuestion?.category || '综合' }}</span>
            <span :class="['pc-badge',
              currentQuestion?.difficulty === 'easy' ? 'pc-badge-easy' :
              currentQuestion?.difficulty === 'medium' ? 'pc-badge-medium' : 'pc-badge-hard']">
              {{ difficultyLabels[currentQuestion?.difficulty] || '中等' }}
            </span>
          </div>

          <div class="pc-question">{{ currentQuestion?.question }}</div>

          <!-- 语音识别模式切换 -->
          <div class="pc-voice-mode">
            <span class="pc-voice-mode-label">语音识别</span>
            <div class="pc-seg">
              <button :class="['pc-seg-btn', !useRealtime && 'active']" @click="useRealtime = false">普通识别</button>
              <button :class="['pc-seg-btn', useRealtime && 'active']" @click="useRealtime = true">实时识别</button>
            </div>
          </div>

          <!-- 实时转写字幕（边说边出字） -->
          <div v-if="liveCaption || (isRecording && useRealtime)" class="pc-live-caption">
            <span class="pc-live-dot"></span>
            <span class="pc-live-text">{{ liveCaption || '正在聆听…' }}</span>
          </div>

          <!-- 答案输入 -->
          <div class="pc-answer-wrap">
            <textarea
              v-model="currentAnswer"
              :placeholder="isRecording ? '🎤 录音中，再次点击麦克风停止...' : isTranscribing ? '⏳ 正在识别语音...' : '请输入您的回答，或点击麦克风按钮语音输入...（Ctrl+Enter 快捷提交）'"
              class="pc-textarea"
              style="height: 170px;"
              :class="isRecording ? 'is-rec' : isTranscribing ? 'is-busy' : ''"
            ></textarea>
            <div class="pc-char-count">{{ currentAnswer.length }} 字</div>
          </div>
          <div v-if="isRecording" class="pc-rec-hint"><span>●</span> 录音中，点击麦克风按钮停止并识别</div>
          <div v-else-if="isTranscribing" class="pc-rec-hint busy"><span>⏳</span> 正在识别语音，请稍候...</div>

          <div class="pc-row" style="justify-content: space-between; margin-top: 18px;">
            <button
              @click="toggleVoiceInput"
              :disabled="isTranscribing"
              :class="['pc-btn-icon', isRecording ? 'is-rec' : isTranscribing ? 'is-busy' : '']"
              :title="isRecording ? '点击停止录音' : isTranscribing ? '识别中...' : '点击开始语音输入'"
            >
              {{ isRecording ? '⏹️' : isTranscribing ? '⏳' : '🎤' }}
            </button>
            <button
              @click="submitAnswer"
              :disabled="!currentAnswer.trim() || isSubmitting"
              class="pc-btn-primary"
            >
              <svg v-if="isSubmitting" class="pc-spin" viewBox="0 0 24 24" fill="none" width="18" height="18">
                <circle class="op25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
                <path class="op75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.4 0 0 5.4 0 12h4z"></path>
              </svg>
              {{ isSubmitting ? '评估中...' : '提交答案' }}
            </button>
          </div>
        </div>

        <!-- 答案评估展示 -->
        <transition name="pc-eva">
          <div v-if="lastEvaluation" class="pc-eval">
            <div class="pc-eval-head">
              <span class="pc-eval-title">第 {{ (lastEvaluation.question_index ?? currentQuestionIndex) + 1 }} 题 · 答案评估</span>
              <div class="pc-score-block">
                <div class="pc-ring" style="width: 56px; height: 56px;">
                  <svg viewBox="0 0 120 120">
                    <circle cx="60" cy="60" r="52" fill="none" stroke="rgba(99,102,241,0.16)" stroke-width="10"></circle>
                    <circle cx="60" cy="60" r="52" fill="none" :stroke="scoreColor(lastEvaluation.score).ring" stroke-width="10" stroke-linecap="round" :stroke-dasharray="ringCirc" :stroke-dashoffset="ringOffset(lastEvaluation.score)"></circle>
                  </svg>
                  <div class="pc-ring-num" :style="{ color: scoreColor(lastEvaluation.score).text }">{{ lastEvaluation.score }}</div>
                </div>
                <span :class="['pc-grade', 'pc-grade-' + (lastEvaluation.grade || 'C')]">{{ lastEvaluation.grade }} 级</span>
              </div>
            </div>

            <div class="pc-fb-grid">
              <div class="pc-fb-card">
                <h4>💡 反馈</h4>
                <p>{{ lastEvaluation.feedback }}</p>
              </div>
              <div class="pc-fb-card violet">
                <h4>📘 参考答案</h4>
                <p>{{ lastEvaluation.reference_answer || '暂无参考答案' }}</p>
              </div>
            </div>

            <!-- 会员满分回答 -->
            <div v-if="lastEvaluation.model_answer" class="pc-fullscore">
              <button class="pc-fs-head" @click="showFullScore = !showFullScore">
                <span class="pc-fs-badge">👑 会员专享</span>
                <span class="pc-fs-title">满分级别标准回答</span>
                <span class="pc-fs-toggle">{{ showFullScore ? '收起 ▲' : '展开 ▼' }}</span>
              </button>
              <div v-show="showFullScore" class="pc-fs-body">
                <p>{{ lastEvaluation.model_answer }}</p>
              </div>
            </div>
            <div v-else class="pc-fs-upsell">
              👑 升级会员，解锁每题的「满分级别标准回答」，对照查漏补缺
            </div>

            <div class="pc-row" style="justify-content: flex-end;">
              <button @click="goNextQuestion" class="pc-btn-primary">{{ lastEvaluation.has_next ? '收起评估' : '🏁 查看总结' }}</button>
            </div>
          </div>
        </transition>
      </div>
    </div>

    <!-- 面试结果 -->
    <div v-else-if="interviewState.status === 'completed'" class="pc-page" style="max-width: 760px; padding: 0;">
      <div class="pc-card pc-fade-up">
        <!-- 总分 -->
        <div class="pc-summary-hero">
          <div class="pc-ring-lg pc-ring" style="width: 160px; height: 160px;">
            <svg viewBox="0 0 120 120">
              <circle cx="60" cy="60" r="52" fill="none" stroke="rgba(99,102,241,0.16)" stroke-width="9"></circle>
              <circle cx="60" cy="60" r="52" fill="none" :stroke="scoreColor(interviewSummary?.total_score).ring" stroke-width="9" stroke-linecap="round" :stroke-dasharray="ringCirc" :stroke-dashoffset="ringOffset(interviewSummary?.total_score)"></circle>
            </svg>
            <div class="pc-ring-num" style="flex-direction: column;">
              <span class="pc-overall-score-num" :style="{ color: scoreColor(interviewSummary?.total_score).text }">{{ interviewSummary?.total_score }}</span>
              <span class="pc-overall-score-label">综合得分</span>
            </div>
          </div>
          <div class="pc-hero-meta">
            <div class="pc-hero-grade-label">总体评级</div>
            <div class="pc-overall-grade" :style="{ color: getGradeColor(interviewSummary?.overall_grade) }">{{ interviewSummary?.overall_grade }}</div>
            <div class="pc-hero-sub">
              共 {{ interviewSummary?.total_questions || interviewSummary?.detailed_results?.length }} 题
              · 用时 {{ formatTime(totalElapsed) }}
            </div>
          </div>
        </div>

        <!-- 详细结果 -->
        <div class="pc-card-pad">
          <h3 class="pc-section-title">📊 逐题明细</h3>
          <div class="pc-detail-list">
            <div v-for="(result, index) in interviewSummary?.detailed_results" :key="index" class="pc-detail-item">
              <div class="pc-di-top">
                <div class="pc-di-q">
                  <span class="pc-muted" style="font-size: 0.78rem;">问题 {{ index + 1 }}</span>
                  <p style="margin-top: 4px;">{{ result.question }}</p>
                </div>
                <span class="pc-di-grade" :style="{ color: getGradeColor(result.grade) }">{{ result.grade }}</span>
              </div>
              <div class="pc-row" style="gap: 12px;">
                <div class="pc-di-bar" style="flex: 1;"><i :style="{ width: (result.score || 0) + '%', background: scoreColor(result.score).bar }"></i></div>
                <span class="pc-di-score" :style="{ color: scoreColor(result.score).text }">{{ result.score }}分</span>
              </div>
            </div>
          </div>

          <!-- 优势亮点 -->
          <div v-if="interviewSummary?.strengths?.length > 0" style="margin-top: 30px;">
            <h3 class="pc-section-title">🌟 优势亮点</h3>
            <div class="pc-grid pc-grid-2">
              <div v-for="(s, i) in interviewSummary.strengths" :key="i" class="pc-strength">• {{ s }}</div>
            </div>
          </div>

          <!-- 薄弱点分析 -->
          <div v-if="interviewSummary?.weaknesses?.length > 0" style="margin-top: 30px;">
            <h3 class="pc-section-title">🎯 薄弱点分析</h3>
            <div class="pc-stack" style="gap: 14px;">
              <div v-for="(weakness, index) in interviewSummary.weaknesses" :key="index" class="pc-weak">
                <div class="pc-weak-head">
                  <span class="pc-weak-cat">{{ weakness.category }}</span>
                  <span class="pc-weak-avg">平均 {{ weakness.avg_score }}分</span>
                </div>
                <div class="pc-weak-bar"><i :style="{ width: (weakness.avg_score || 0) + '%' }"></i></div>
                <p>{{ weakness.suggestion }}</p>
                <div class="pc-weak-tags">
                  <span v-for="resource in weakness.resources" :key="resource">{{ resource }}</span>
                </div>
              </div>
            </div>
          </div>

          <!-- 学习建议 -->
          <div v-if="interviewSummary?.recommendations?.length > 0" style="margin-top: 30px;">
            <h3 class="pc-section-title">📚 学习建议</h3>
            <div class="pc-rec">
              <ul>
                <li v-for="(rec, index) in interviewSummary.recommendations" :key="index">{{ rec }}</li>
              </ul>
            </div>
          </div>

          <!-- 重新开始 -->
          <div class="pc-row" style="justify-content: center; margin-top: 32px;">
            <button @click="resetInterview" class="pc-btn-primary">🔄 重新面试</button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import { authState } from '../store/auth'

const positions = [
  'Java Developer', 'Backend Developer', 'Frontend Developer',
  'Full Stack Developer', 'System Architect', 'Data Engineer', 'DevOps Engineer'
]

const levels = [
  { value: 'P5', label: '初级工程师' },
  { value: 'P6', label: '中级工程师' },
  { value: 'P7', label: '高级工程师' },
  { value: 'Staff', label: '技术专家' }
]

const techStacks = [
  { label: 'Java', value: 'Java' },
  { label: 'JVM', value: 'JVM' },
  { label: 'Spring', value: 'Spring' },
  { label: 'Redis', value: 'Redis' },
  { label: 'MySQL', value: 'MySQL' },
  { label: 'Kafka', value: 'Kafka' },
  { label: 'System Design', value: 'System Design' },
  { label: 'Distributed', value: 'Distributed' },
  { label: 'Go', value: 'Go' },
  { label: 'Python', value: 'Python' },
  { label: '前端', value: 'Frontend' },
  { label: 'Docker/K8s', value: 'Cloud Native' }
]

const difficultyLabels = {
  easy: '简单',
  medium: '中等',
  hard: '困难'
}

const config = ref({
  position: 'Java Developer',
  level: 'P6',
  tech_stack: ['Java'],
  question_count: 5
})

// 自定义题目（可选）：用户在配置页输入，优先于知识库生成
const useCustom = ref(false)
const customQuestionsText = ref('')
const customQuestionCount = computed(() =>
  useCustom.value
    ? customQuestionsText.value.split('\n').map(s => s.trim()).filter(Boolean).length
    : 0
)

// 语音识别模式：实时（WebSocket 流式）/ 普通（录音完成后上传）
const useRealtime = ref(true)
const liveCaption = ref('')      // 实时识别的临时字幕（未提交）
const asrWs = ref(null)          // 实时识别 WebSocket 连接

const interviewState = ref(null)
const currentAnswer = ref('')
const lastEvaluation = ref(null)
const interviewSummary = ref(null)
const isRecording = ref(false)
const isTranscribing = ref(false)
const isSubmitting = ref(false)
const showFullScore = ref(true)   // 会员满分回答默认展开
const startLoading = ref(false)
const toast = ref('')
let toastTimer = null
let recognition = null
let mediaRecorder = null
let audioChunks = []

// 计时器
const now = ref(Date.now())
const totalStart = ref(0)
const questionStart = ref(0)
let tickTimer = null
const formatTime = (ms) => {
  const s = Math.floor(ms / 1000)
  const m = Math.floor(s / 60)
  return `${String(m).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`
}
const totalElapsed = computed(() => totalStart.value ? now.value - totalStart.value : 0)
const questionElapsed = computed(() => questionStart.value ? now.value - questionStart.value : 0)

// 评分圆环（真实色值，避免依赖已失效的 Tailwind 类）
const ringCirc = 2 * Math.PI * 52
const ringOffset = (score) => ringCirc * (1 - (score || 0) / 100)
const scoreColor = (s) => {
  if (s >= 90) return { text: '#16a34a', bar: '#22c55e', ring: '#16a34a' }
  if (s >= 80) return { text: '#65a30d', bar: '#84cc16', ring: '#65a30d' }
  if (s >= 70) return { text: '#d97706', bar: '#f59e0b', ring: '#f59e0b' }
  if (s >= 60) return { text: '#ea580c', bar: '#f97316', ring: '#f97316' }
  return { text: '#dc2626', bar: '#ef4444', ring: '#dc2626' }
}

const currentQuestionIndex = computed(() => interviewState.value?.current_index || 0)
const currentQuestion = computed(() => interviewState.value?.questions[currentQuestionIndex.value])
const isLastQuestion = computed(() => currentQuestionIndex.value === (interviewState.value?.questions.length - 1))

const showToast = (msg) => {
  toast.value = msg
  if (toastTimer) clearTimeout(toastTimer)
  toastTimer = setTimeout(() => { toast.value = '' }, 4000)
}

const toggleTech = (tech) => {
  const index = config.value.tech_stack.indexOf(tech)
  if (index > -1) {
    config.value.tech_stack.splice(index, 1)
  } else {
    config.value.tech_stack.push(tech)
  }
}

const startInterview = async () => {
  if (startLoading.value) return
  startLoading.value = true
  try {
    const userQuestions = useCustom.value
      ? customQuestionsText.value.split('\n').map(s => s.trim()).filter(Boolean).slice(0, 30)
      : []
    const response = await fetch('/api/interview/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...config.value, user_questions: userQuestions })
    })
    const data = await response.json()
    interviewState.value = {
      ...data,
      current_index: 0,
      answers: [],
      status: 'in_progress'
    }
    totalStart.value = Date.now()
    questionStart.value = Date.now()
  } catch (error) {
    console.error('Failed to start interview:', error)
    showToast('面试启动失败，请检查后端服务是否运行')
  } finally {
    startLoading.value = false
  }
}

const submitAnswer = async () => {
  if (!currentAnswer.value.trim() || isSubmitting.value) return
  isSubmitting.value = true
  try {
    const response = await fetch(`/api/interview/${interviewState.value.interview_id}/answer`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ answer: currentAnswer.value })
    })
    if (!response.ok) throw new Error(`HTTP ${response.status}`)
    const data = await response.json()
    if (data.type === 'error') {
      showToast(`提交失败: ${data.message}`)
      return
    }
    lastEvaluation.value = data
    currentAnswer.value = ''
    if (data.has_next) {
      interviewState.value.current_index = data.next_question
        ? data.next_question.index
        : (interviewState.value.current_index || 0) + 1
    } else {
      await getSummary()
    }
  } catch (error) {
    console.error('Failed to submit answer:', error)
    showToast('提交答案失败，请检查后端服务是否正常运行')
  } finally {
    isSubmitting.value = false
  }
}

const goNextQuestion = async () => {
  const data = lastEvaluation.value
  if (!data) return
  lastEvaluation.value = null
  if (!data.has_next) {
    await getSummary()
  }
}

const getSummary = async () => {
  try {
    const response = await fetch(`/api/interview/${interviewState.value.interview_id}/summary`)
    const data = await response.json()
    interviewSummary.value = data
    interviewState.value.status = 'completed'
  } catch (error) {
    console.error('Failed to get summary:', error)
    showToast('获取总结失败，请重试')
  }
}

const resetInterview = () => {
  if (asrWs.value) { try { asrWs.value.close() } catch {} asrWs.value = null }
  if (mediaRecorder && mediaRecorder.state !== 'inactive') { try { mediaRecorder.stop() } catch {} }
  liveCaption.value = ''
  interviewState.value = null
  interviewSummary.value = null
  lastEvaluation.value = null
  currentAnswer.value = ''
  totalStart.value = 0
  questionStart.value = 0
}

const mimeTypeSupported = () => {
  return ['audio/webm', 'audio/ogg', 'audio/mp4'].find(t => MediaRecorder.isTypeSupported(t)) || ''
}

// 把识别文本追加到答案框（普通/实时共用）
const commitAsr = (text) => {
  text = (text || '').trim()
  if (!text) return
  const sep = currentAnswer.value && !currentAnswer.value.endsWith('，') && !currentAnswer.value.endsWith('。') ? '，' : ''
  currentAnswer.value = (currentAnswer.value + sep + text).trim()
}

const toggleVoiceInput = async () => {
  if (isRecording.value) {
    stopVoiceInput()
    return
  }
  let stream
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true })
  } catch (e) {
    showToast('无法获取麦克风权限，请在浏览器地址栏左侧允许麦克风访问')
    return
  }
  if (useRealtime.value) startRealtimeAsr(stream)
  else startRestAsr(stream)
}

// ── 普通识别：录完整段后上传 REST 接口 ──
const startRestAsr = (stream) => {
  audioChunks = []
  const mimeType = mimeTypeSupported()
  mediaRecorder = new MediaRecorder(stream, mimeType ? { mimeType } : {})
  mediaRecorder.ondataavailable = (e) => {
    if (e.data.size > 0) audioChunks.push(e.data)
  }
  mediaRecorder.onstop = async () => {
    stream.getTracks().forEach(t => t.stop())
    if (audioChunks.length === 0) return
    isTranscribing.value = true
    try {
      const blob = new Blob(audioChunks, { type: mimeType || 'audio/webm' })
      const formData = new FormData()
      formData.append('file', blob, `recording.${mimeType.includes('ogg') ? 'ogg' : mimeType.includes('mp4') ? 'mp4' : 'webm'}`)
      const resp = await fetch('/api/voice/asr', { method: 'POST', body: formData })
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
      const data = await resp.json()
      if (data.text && !data.text.startsWith('[')) {
        commitAsr(data.text)
      } else if (data.text) {
        showToast(data.text)
      }
    } catch (e) {
      console.error('ASR failed:', e)
      showToast('语音识别失败，请重试或手动输入')
    } finally {
      isTranscribing.value = false
      audioChunks = []
    }
  }
  mediaRecorder.start()
  isRecording.value = true
}

// ── 实时识别：WebSocket 流式，边说边出字 ──
const startRealtimeAsr = (stream) => {
  const cid = (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : String(Date.now() + Math.random())
  const proto = location.protocol === 'https:' ? 'wss' : 'ws'
  const token = authState.token
  const url = `${proto}://${location.host}/ws/asr/${cid}${token ? '?token=' + encodeURIComponent(token) : ''}`
  const ws = new WebSocket(url)
  ws.binaryType = 'arraybuffer'
  let started = false
  ws.onopen = () => {
    const mimeType = mimeTypeSupported()
    audioChunks = []
    try {
      mediaRecorder = new MediaRecorder(stream, mimeType ? { mimeType } : {})
    } catch (e) {
      showToast('当前浏览器不支持实时录音，已切换普通识别')
      try { ws.close() } catch {}
      startRestAsr(stream)
      return
    }
    mediaRecorder.ondataavailable = (e) => {
      if (e.data && e.data.size > 0) {
        e.data.arrayBuffer().then(buf => {
          if (ws.readyState === 1) ws.send(buf)
        }).catch(() => {})
      }
    }
    mediaRecorder.onstop = () => {
      stream.getTracks().forEach(t => t.stop())
      if (ws.readyState === 1) ws.send(JSON.stringify({ type: 'end' }))
      isTranscribing.value = true
    }
    mediaRecorder.start(1000)   // 每 1s 产出一片，推流实现“实时感”
    isRecording.value = true
    started = true
  }
  ws.onmessage = (ev) => {
    let msg
    try { msg = JSON.parse(ev.data) } catch { return }
    if (msg.type === 'partial') {
      liveCaption.value = msg.text || ''
    } else if (msg.type === 'final') {
      commitAsr(msg.text || '')
      finishRealtime()
    } else if (msg.type === 'error') {
      showToast(msg.message || '语音识别失败')
      finishRealtime()
    } else if (msg.type === 'cancelled') {
      finishRealtime()
    }
  }
  ws.onerror = () => {
    if (!started) {
      // 连接未建立即失败，退回普通识别
      try { startRestAsr(stream) } catch { showToast('语音识别暂不可用，请手动输入') }
    } else {
      showToast('实时识别中断，请重试或手动输入')
      finishRealtime()
    }
  }
  ws.onclose = () => {
    isRecording.value = false
    isTranscribing.value = false
  }
  asrWs.value = ws
}

const finishRealtime = () => {
  liveCaption.value = ''
  if (asrWs.value) { try { asrWs.value.close() } catch {} asrWs.value = null }
  isRecording.value = false
  isTranscribing.value = false
}

const stopVoiceInput = () => {
  if (mediaRecorder && mediaRecorder.state !== 'inactive') {
    mediaRecorder.stop()   // 触发 onstop：实时模式发送 end / 普通模式上传
  } else if (asrWs.value) {
    try { asrWs.value.send(JSON.stringify({ type: 'end' })) } catch {}
  }
  isRecording.value = false
}

const getGradeColor = (grade) => {
  switch (grade) {
    case 'A': return '#059669'
    case 'B': return '#4d7c0f'
    case 'C': return '#b45309'
    case 'D': return '#c2410c'
    case 'F': return '#b91c1c'
    default: return '#8b85a8'
  }
}

// 翻题时重置本题计时
watch(currentQuestionIndex, () => {
  questionStart.value = Date.now()
})

// Ctrl+Enter 快捷提交
const onKeydown = (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
    if (interviewState.value?.status === 'in_progress' && !isSubmitting.value) {
      submitAnswer()
    }
  }
}

onMounted(() => {
  tickTimer = setInterval(() => { now.value = Date.now() }, 1000)
  window.addEventListener('keydown', onKeydown)
})

onUnmounted(() => {
  if (tickTimer) clearInterval(tickTimer)
  if (toastTimer) clearTimeout(toastTimer)
  window.removeEventListener('keydown', onKeydown)
  if (asrWs.value) { try { asrWs.value.close() } catch {} }
  if (mediaRecorder && mediaRecorder.state !== 'inactive') {
    mediaRecorder.stop()
  }
})
</script>

<style scoped>
.brand-logo {
  width: 44px; height: 44px; border-radius: 13px;
  background: linear-gradient(135deg, #6366f1, #d946ef);
  display: flex; align-items: center; justify-content: center; font-size: 1.3rem;
  box-shadow: 0 12px 26px -10px rgba(124, 58, 237, 0.6);
  flex-shrink: 0;
}
.pc-chip-main { font-weight: 700; }

/* 录音/识别 输入态描边 */
.pc-textarea.is-rec { border-color: rgba(239, 68, 68, 0.45); box-shadow: 0 0 0 4px rgba(239, 68, 68, 0.14); }
.pc-textarea.is-busy { border-color: rgba(245, 158, 11, 0.45); box-shadow: 0 0 0 4px rgba(245, 158, 11, 0.14); }

.pc-rec-hint { display: flex; align-items: center; gap: 8px; margin-top: 10px; font-size: 0.84rem; color: #dc2626; }
.pc-rec-hint.busy { color: #d97706; }
.pc-rec-hint span { animation: pc-pulse-dot 1.3s infinite; }
@keyframes pc-pulse-dot { 0%, 100% { opacity: 1; } 50% { opacity: 0.3; } }

/* 评分环数字 */
.pc-ring-num { font-size: 1.05rem; font-weight: 800; }
.pc-ring-lg .pc-ring-num { font-size: 2.6rem; }
.pc-overall-score-num { font-weight: 900; line-height: 1; }
.pc-overall-score-label { font-size: 0.8rem; color: var(--muted); margin-top: 4px; }

/* 旋转加载 */
.pc-spin { animation: pc-rot 0.8s linear infinite; }
.pc-spin .op25 { opacity: 0.25; }
.pc-spin .op75 { opacity: 0.75; }
@keyframes pc-rot { to { transform: rotate(360deg); } }

/* 错误提示 toast（顶部居中，玻璃红） */
.pc-toast {
  position: fixed; top: 18px; left: 50%; transform: translateX(-50%); z-index: 60;
  padding: 12px 22px; border-radius: 14px; background: rgba(220, 38, 38, 0.92);
  color: #fff; font-size: 0.88rem; font-weight: 600; box-shadow: 0 14px 30px -10px rgba(220, 38, 38, 0.6);
  backdrop-filter: blur(8px);
}

/* 自定义题目开关 */
.pc-label.pc-between { justify-content: space-between; }
.pc-switch {
  width: 44px; height: 24px; border-radius: 999px; flex-shrink: 0;
  background: rgba(99, 102, 241, 0.18); border: 1px solid rgba(99, 102, 241, 0.25);
  position: relative; cursor: pointer; transition: all .25s; padding: 0;
}
.pc-switch i {
  position: absolute; top: 2px; left: 2px; width: 18px; height: 18px; border-radius: 50%;
  background: #fff; box-shadow: 0 2px 6px rgba(79, 70, 229, .35); transition: all .25s;
}
.pc-switch.on { background: linear-gradient(135deg, #6366f1, #d946ef); border-color: transparent; }
.pc-switch.on i { left: 24px; }
.pc-custom-q { margin-top: 12px; }

/* 语音识别模式切换 */
.pc-voice-mode { display: flex; align-items: center; gap: 12px; margin-bottom: 14px; }
.pc-voice-mode-label { font-size: 0.82rem; color: var(--muted); font-weight: 600; }
.pc-seg {
  display: inline-flex; background: rgba(99, 102, 241, 0.1);
  border: 1px solid rgba(99, 102, 241, 0.18); border-radius: 999px; padding: 3px;
}
.pc-seg-btn {
  border: none; background: transparent; color: #4b4565; padding: 6px 16px;
  border-radius: 999px; font-size: 0.82rem; font-weight: 600; cursor: pointer; transition: all .2s;
}
.pc-seg-btn.active {
  background: linear-gradient(135deg, #6366f1, #d946ef); color: #fff;
  box-shadow: 0 8px 18px -8px rgba(124, 58, 237, .55);
}

/* 实时转写字幕（边说边出字） */
.pc-live-caption {
  display: flex; align-items: flex-start; gap: 10px; margin-bottom: 14px;
  padding: 12px 14px; border-radius: 14px; min-height: 46px;
  background: rgba(99, 102, 241, 0.07); border: 1px dashed rgba(99, 102, 241, 0.35);
}
.pc-live-dot {
  width: 9px; height: 9px; border-radius: 50%; background: #ef4444;
  margin-top: 5px; flex-shrink: 0; animation: pc-pulse-dot 1.3s infinite;
}
.pc-live-text { font-size: 0.95rem; color: #312e81; line-height: 1.5; }

/* 自定义题目展开/收起过渡 */
.pc-fade-enter-active, .pc-fade-leave-active { transition: opacity .25s ease, transform .25s ease; }
.pc-fade-enter-from, .pc-fade-leave-to { opacity: 0; transform: translateY(-6px); }
</style>
