import request from './request'

// ============ 认证 ============
export function login(username, password) {
  return request.post('/auth/login', { username, password })
}
export function changePassword(oldPassword, newPassword) {
  return request.post('/auth/change-password', { old_password: oldPassword, new_password: newPassword })
}
export function getCurrentUser() {
  return request.get('/auth/me')
}

// ============ 用户管理 ============
export function listUsers() {
  return request.get('/users')
}
export function createUser(data) {
  return request.post('/users', data)
}
export function updateUser(id, data) {
  return request.put(`/users/${id}`, data)
}
export function deleteUser(id) {
  return request.delete(`/users/${id}`)
}
export function resetPassword(id) {
  return request.post(`/users/${id}/reset-password`)
}

// ============ PLC配置 ============
export function getPlcConfig() {
  return request.get('/plc/config')
}
export function savePlcConfig(data) {
  return request.post('/plc/config', data)
}
export function testPlcConnection(ip, rack = 0, slot = 1) {
  return request.post('/plc/test', { ip, rack, slot })
}
export function getRealtimeData() {
  return request.get('/plc/realtime')
}
export function reloadPlcConfig() {
  return request.post('/plc/reload')
}

// ============ PLC写入（监控强制） ============
export function writePlcPoint(name, value) {
  return request.post('/plc/write', { name, value })
}
export function writePlcPointsBatch(items) {
  return request.post('/plc/write-batch', { items })
}

// ============ 数据查询 ============
export function queryHistory(startTime, endTime, fields = null) {
  return request.post('/data/history', { start_time: startTime, end_time: endTime, fields })
}
export function downloadHistory(startTime, endTime, fields = null) {
  return request.post('/data/download', { start_time: startTime, end_time: endTime, fields }, {
    responseType: 'blob'
  })
}
export function getFieldInfo() {
  return request.get('/data/fields')
}

// ============ 检测记录（2D / 2.5D / 点云） ============
export function listRecords(category) {
  return request.get(`/records/${category}`)
}

// 记录附件白名单文件地址（BMP/CSV/JSON），rel 为后端返回的相对路径
export function recordFileUrl(category, rel) {
  if (!rel) return ''
  return `/api/records/file?category=${category}&rel=${encodeURIComponent(rel)}`
}

// ============ 系统 ============
export function getHealth() {
  return request.get('/health')
}
