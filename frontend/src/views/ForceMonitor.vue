<template>
  <div class="force-monitor">
    <!-- 顶部状态栏 -->
    <el-card class="status-card">
      <div class="status-bar">
        <div class="status-left">
          <el-tag :type="connected ? 'success' : 'danger'" size="small" class="conn-tag">
            <span class="status-dot" :class="{ active: connected }"></span>
            PLC {{ connected ? '已连接' : '未连接' }}
          </el-tag>
          <el-tag type="info" size="small">数据点：{{ points.length }}</el-tag>
          <el-tag type="info" size="small">最后更新：{{ lastUpdateTime || '--' }}</el-tag>
        </div>
        <div class="status-right">
          <el-button size="small" @click="loadPoints" :loading="loading">
            <el-icon><Refresh /></el-icon> 刷新配置
          </el-button>
          <el-button size="small" @click="clearAllWriteValues">
            <el-icon><Delete /></el-icon> 清空写入值
          </el-button>
        </div>
      </div>
    </el-card>

    <!-- 数据点监控表格 -->
    <el-card class="table-card">
      <template #header>
        <div class="card-header">
          <span>点位监控与强制写入</span>
          <span class="header-tip">
            <el-icon><InfoFilled /></el-icon>
            实时读取各点位当前值，可在「写入值」列指定数值后点击写入
          </span>
        </div>
      </template>

      <el-table
        ref="tableRef"
        :data="points"
        border
        size="default"
        style="width: 100%"
        @selection-change="handleSelectionChange"
        row-key="name"
      >
        <el-table-column type="selection" width="50" align="center" />
        <el-table-column type="index" label="#" width="55" align="center" />
        <el-table-column prop="name" label="地址名称" min-width="140">
          <template #default="{ row }">
            <span class="point-name">{{ row.name }}</span>
            <el-tag v-if="row.is_trigger === 1" size="small" type="warning" class="trigger-tag">触发</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="db_number" label="DB块" width="80" align="center" />
        <el-table-column prop="offset" label="偏移" width="80" align="center" />
        <el-table-column prop="data_type" label="类型" width="90" align="center">
          <template #default="{ row }">
            <el-tag size="small" :type="typeTagColor(row.data_type)">{{ row.data_type }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="当前值（实时）" width="160" align="center">
          <template #default="{ row }">
            <span class="current-value" :class="{ 'value-changed': changedPoints[row.name] }">
              {{ formatValue(latestData[row.name]) }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="写入值" min-width="200" align="center">
          <template #default="{ row }">
            <!-- BOOL 类型用开关 -->
            <el-switch
              v-if="row.data_type === 'BOOL'"
              v-model="writeValues[row.name]"
              :active-value="1"
              :inactive-value="0"
              active-text="ON"
              inactive-text="OFF"
              inline-prompt
            />
            <!-- REAL 类型用小数输入 -->
            <el-input-number
              v-else-if="row.data_type === 'REAL'"
              v-model="writeValues[row.name]"
              :precision="4"
              :step="0.1"
              :controls="false"
              size="small"
              style="width: 140px"
              placeholder="输入浮点值"
            />
            <!-- BYTE 类型 -->
            <el-input-number
              v-else-if="row.data_type === 'BYTE'"
              v-model="writeValues[row.name]"
              :min="0"
              :max="255"
              :controls="false"
              size="small"
              style="width: 140px"
              placeholder="0~255"
            />
            <!-- INT 类型 -->
            <el-input-number
              v-else
              v-model="writeValues[row.name]"
              :min="-32768"
              :max="32767"
              :controls="false"
              size="small"
              style="width: 140px"
              placeholder="-32768~32767"
            />
          </template>
        </el-table-column>
        <el-table-column label="操作" width="110" align="center" fixed="right">
          <template #default="{ row }">
            <el-button
              type="primary"
              size="small"
              :loading="writingRow === row.name"
              @click="handleWriteSingle(row)"
            >
              <el-icon><Upload /></el-icon> 写入
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <!-- 底部批量操作栏 -->
    <el-card class="batch-card">
      <div class="batch-bar">
        <div class="batch-left">
          <span>已选择 <b class="selected-count">{{ selectedPoints.length }}</b> 个点位</span>
          <el-button size="small" @click="selectAll" :disabled="!points.length">全选</el-button>
          <el-button size="small" @click="clearSelection" :disabled="!selectedPoints.length">取消选择</el-button>
        </div>
        <div class="batch-right">
          <el-button
            type="warning"
            size="default"
            :loading="batchWriting"
            :disabled="!selectedPoints.length"
            @click="handleWriteBatch"
          >
            <el-icon><Promotion /></el-icon> 批量写入选中项（{{ selectedPoints.length }}）
          </el-button>
        </div>
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted, onUnmounted, computed } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh, Delete, InfoFilled, Upload, Promotion } from '@element-plus/icons-vue'
import { WsClient } from '@/utils/ws'
import request from '@/api/request'
import { writePlcPoint, writePlcPointsBatch } from '@/api'

const tableRef = ref(null)
const loading = ref(false)
const writingRow = ref('')
const batchWriting = ref(false)
const points = ref([])
const latestData = ref({})
const writeValues = reactive({})
const changedPoints = reactive({})
const selectedPoints = ref([])
const connected = ref(false)
const lastUpdateTime = ref('')

let ws = null
let valueChangeTimers = {}
let lastUpdateTimer = null  // 最后更新时间显示节流，避免每次WS消息都触发响应式更新

const enabledPoints = computed(() => points.value.filter(p => p.enabled === 1))

function typeTagColor(type) {
  const map = { BOOL: 'danger', BYTE: 'info', INT: 'primary', REAL: 'success' }
  return map[type] || 'info'
}

function formatValue(val) {
  if (val === undefined || val === null) return '--'
  if (typeof val === 'number' && !Number.isInteger(val)) return val.toFixed(4)
  return val
}

async function loadPoints() {
  loading.value = true
  try {
    const pts = await request.get('/plc/points')
    points.value = pts.filter(p => p.enabled === 1)
    // 初始化写入值
    points.value.forEach(p => {
      if (!(p.name in writeValues)) {
        writeValues[p.name] = p.data_type === 'REAL' ? 0.0 : 0
      }
    })
  } catch (e) {
    console.error('加载数据点失败', e)
    ElMessage.error('加载数据点失败')
  } finally {
    loading.value = false
  }
}

function handleWsMessage(data) {
  // 从 WS 消息中读取 PLC 真实连接状态，而非只要收到消息就认为已连接
  if (typeof data._plc_connected === 'boolean') {
    connected.value = data._plc_connected
  }
  // 检测值变化，用于高亮
  points.value.forEach(p => {
    const oldVal = latestData.value[p.name]
    const newVal = data[p.name]
    if (oldVal !== undefined && oldVal !== newVal) {
      changedPoints[p.name] = true
      if (valueChangeTimers[p.name]) clearTimeout(valueChangeTimers[p.name])
      valueChangeTimers[p.name] = setTimeout(() => {
        changedPoints[p.name] = false
      }, 800)
    }
  })
  latestData.value = data
  // 最后更新时间显示节流到500ms，避免每次WS消息都触发响应式更新
  if (!lastUpdateTimer) {
    lastUpdateTimer = setTimeout(() => {
      lastUpdateTimer = null
      lastUpdateTime.value = new Date().toLocaleTimeString('zh-CN', { hour12: false })
    }, 500)
  }
}

function handleSelectionChange(rows) {
  selectedPoints.value = rows
}

function selectAll() {
  tableRef.value?.toggleAllSelection()
}

function clearSelection() {
  tableRef.value?.clearSelection()
}

function clearAllWriteValues() {
  ElMessageBox.confirm('确定清空所有写入值？', '提示', { type: 'warning' }).then(() => {
    points.value.forEach(p => {
      writeValues[p.name] = p.data_type === 'REAL' ? 0.0 : 0
    })
    ElMessage.success('已清空')
  }).catch(() => {})
}

async function handleWriteSingle(row) {
  const value = writeValues[row.name]
  if (value === undefined || value === null || value === '') {
    ElMessage.warning('请先输入写入值')
    return
  }
  try {
    writingRow.value = row.name
    await writePlcPoint(row.name, value)
    // 乐观更新当前值，让用户立即看到写入效果
    latestData.value[row.name] = value
    changedPoints[row.name] = true
    if (valueChangeTimers[row.name]) clearTimeout(valueChangeTimers[row.name])
    valueChangeTimers[row.name] = setTimeout(() => {
      changedPoints[row.name] = false
    }, 800)
    ElMessage.success(`写入成功：${row.name} = ${value}`)
  } catch (e) {
    console.error(e)
    ElMessage.error(`写入失败：${e.response?.data?.detail || e.message}`)
  } finally {
    writingRow.value = ''
  }
}

async function handleWriteBatch() {
  if (selectedPoints.value.length === 0) {
    ElMessage.warning('请先选择要写入的点位')
    return
  }
  const items = selectedPoints.value.map(p => ({
    name: p.name,
    value: writeValues[p.name]
  }))
  // 校验
  for (const item of items) {
    if (item.value === undefined || item.value === null || item.value === '') {
      ElMessage.warning(`点位「${item.name}」的写入值为空`)
      return
    }
  }
  try {
    await ElMessageBox.confirm(
      `确定批量写入 ${items.length} 个点位？此操作将直接修改PLC数据，请谨慎操作！`,
      '批量写入确认',
      { type: 'warning', confirmButtonText: '确认写入', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  try {
    batchWriting.value = true
    const res = await writePlcPointsBatch(items)
    // 乐观更新成功写入的当前值
    res.results.forEach(r => {
      if (r.success) {
        latestData.value[r.name] = r.value
        changedPoints[r.name] = true
        if (valueChangeTimers[r.name]) clearTimeout(valueChangeTimers[r.name])
        valueChangeTimers[r.name] = setTimeout(() => {
          changedPoints[r.name] = false
        }, 800)
      }
    })
    if (res.failed === 0) {
      ElMessage.success(`批量写入成功：${res.success}/${res.total}`)
    } else {
      const failedNames = res.results.filter(r => !r.success).map(r => r.name).join('、')
      ElMessage.warning(`部分写入失败：成功${res.success}，失败${res.failed}（${failedNames}）`)
    }
  } catch (e) {
    console.error(e)
    ElMessage.error(`批量写入失败：${e.response?.data?.detail || e.message}`)
  } finally {
    batchWriting.value = false
  }
}

onMounted(async () => {
  await loadPoints()
  const wsUrl = (import.meta.env.VITE_WS_BASE || '/ws') + '/realtime'
  ws = new WsClient(wsUrl, handleWsMessage)
  ws.connect()
})

onUnmounted(() => {
  ws && ws.close()
  Object.values(valueChangeTimers).forEach(t => clearTimeout(t))
  if (lastUpdateTimer) clearTimeout(lastUpdateTimer)
})
</script>

<style scoped lang="scss">
.force-monitor {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.status-card,
.table-card,
.batch-card {
  background: var(--bg-card);
  border: 1px solid var(--border-color);
  border-radius: 8px;
}

.status-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.status-left {
  display: flex;
  align-items: center;
  gap: 12px;
}

.status-right {
  display: flex;
  gap: 8px;
}

.conn-tag {
  display: flex;
  align-items: center;
  gap: 6px;
}

.status-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #f44336;
  &.active {
    background: #4caf50;
    box-shadow: 0 0 6px #4caf50;
  }
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.header-tip {
  font-size: 12px;
  color: var(--text-secondary);
  display: flex;
  align-items: center;
  gap: 4px;
}

.point-name {
  font-weight: 500;
  color: var(--text-primary);
}

.trigger-tag {
  margin-left: 6px;
}

.current-value {
  font-family: 'Consolas', monospace;
  font-size: 16px;
  font-weight: 600;
  color: #4fc3f7;
  transition: color 0.3s, text-shadow 0.3s;
  &.value-changed {
    color: #ff9800;
    text-shadow: 0 0 8px rgba(255, 152, 0, 0.6);
  }
}

.batch-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.batch-left {
  display: flex;
  align-items: center;
  gap: 12px;
  color: var(--text-secondary);
}

.selected-count {
  color: #ff9800;
  font-size: 16px;
}

.batch-right {
  display: flex;
  gap: 8px;
}

:deep(.el-table) {
  background: transparent;
  --el-table-bg-color: transparent;
  --el-table-tr-bg-color: transparent;
  --el-table-header-bg-color: rgba(79, 195, 247, 0.05);
  --el-table-border-color: var(--border-color);
  --el-table-text-color: var(--text-primary);
  --el-table-header-text-color: var(--text-secondary);
}

:deep(.el-table__row:hover > td) {
  background-color: rgba(79, 195, 247, 0.05) !important;
}

:deep(.el-card__body) {
  padding: 16px;
}
</style>
