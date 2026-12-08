import { http } from './request.js'

export function startInterview(config) {
  return http.post('/api/interview/start', config)
}
export function submitAnswer(interviewId, answer) {
  return http.post(`/api/interview/${interviewId}/answer`, { answer })
}
export function getSummary(interviewId) {
  return http.get(`/api/interview/${interviewId}/summary`)
}
export function getHistory(limit = 20, offset = 0) {
  return http.get('/api/interview/history', { limit, offset })
}
export function getHistoryDetail(interviewId) {
  return http.get(`/api/interview/history/${interviewId}`)
}
export function deleteHistory(interviewId) {
  return http.del(`/api/interview/history/${interviewId}`)
}
export function searchKnowledge(query, topK = 5, domain = '') {
  return http.post('/api/knowledge/search', { query, top_k: topK, domain })
}
export function getDocument(source) {
  return http.get(`/api/knowledge/doc`, { source })
}
// Auth
export function wxLogin(code) {
  return http.post('/api/auth/wx-login', { code })
}
