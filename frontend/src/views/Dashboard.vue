<template>
  <div class="dashboard">
    <!-- 顶部数据卡片 -->
    <div class="data-cards">
      <div v-for="item in displayPoints" :key="item.name" class="data-card"
        :class="{ 'card-focused': focusedPoint === item.name }"
        :style="{ borderColor: item.color }"
        @click="toggleFocus(item.name)">
        <div class="card-label">{{ item.name }}</div>
        <div class="card-value" :style="{ color: item.color }">{{ formatValue(latestData[item.name]) }}</div>
      </div>
    </div>

    <!-- 实时曲线图 -->
    <div class="chart-section">
      <div class="section-header">
        <h3>
          {{ focusedPoint ? `「${focusedPoint}」详情` : (chartMode === 'normalized' ? '归一化趋势总览（0~1）' : '实时趋势曲线') }}
        </h3>
        <div class="chart-controls">
          <el-radio-group v-model="chartMode" size="small" @change="onModeChange">
            <el-radio-button value="normalized">归一化总览</el-radio-button>
            <el-radio-button value="raw">原始值</el-radio-button>
          </el-radio-group>
          <el-button v-if="focusedPoint" size="small" @click="focusedPoint = null">返回总览</el-button>
          <el-select v-model="visibleNames" multiple placeholder="选择显示曲线" size="small" style="width: 220px">
            <el-option v-for="p in displayPoints" :key="p.name" :label="p.name" :value="p.name" />
          </el-select>
          <el-button size="small" @click="clearData">清空曲线</el-button>
        </div>
      </div>
      <div ref="chartRef" class="chart-container"></div>
    </div>

    <!-- 采集状态 -->
    <div class="status-bar" :class="{ 'status-disconnected': !connected }">
      <div class="status-item">
        <span class="status-label">PLC连接</span>
        <el-tag :type="connected ? 'success' : 'danger'" size="small" effect="dark">
          <span class="status-dot" :class="{ active: connected }"></span>
          {{ connected ? '已连接' : '未连接' }}
        </el-tag>
      </div>
      <div class="status-divider"></div>
      <div class="status-item">
        <span class="status-label">采集状态</span>
        <el-tag type="success" size="small" effect="dark">
          <span class="status-dot active"></span> 连续采集中
        </el-tag>
      </div>
      <div class="status-divider"></div>
      <div class="status-item">
        <span class="status-label">实际周期</span>
        <span class="stat-value">{{ actualInterval > 0 ? actualInterval.toFixed(1) + ' ms' : '--' }}</span>
      </div>
      <div class="status-divider"></div>
      <div class="status-item">
        <span class="status-label">读取耗时</span>
        <span class="stat-value">{{ readElapsed > 0 ? readElapsed.toFixed(1) + ' ms' : '--' }}</span>
      </div>
      <div class="status-divider"></div>
      <div class="status-item">
        <span class="status-label">数据点数</span>
        <span class="stat-value">{{ displayPoints.length }}</span>
      </div>
      <div class="status-divider"></div>
      <div class="status-item">
        <span class="status-label">曲线点数</span>
        <span class="stat-value">{{ dataPointsCount }}</span>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted, computed, watch } from 'vue'
import * as echarts from 'echarts'
import { WsClient } from '@/utils/ws'
import request from '@/api/request'

const COLORS = [
  '#4fc3f7', '#ff9800', '#4caf50', '#e91e63', '#9c27b0',
  '#00bcd4', '#ff5722', '#8bc34a', '#ffc107', '#03a9f4',
  '#f06292', '#ba68c8', '#795548', '#66bb6a', '#42a5f5',
  '#ffa726', '#ab47bc', '#26c6da', '#ef5350', '#9ccc65'
]

const chartRef = ref(null)
let chart = null
let ws = null
const allPoints = ref([])
const latestData = ref({})
const connected = ref(false)
const actualInterval = ref(0)
const readElapsed = ref(0)
let statsTimer = null
// 图表数据用普通数组（非响应式），避免高频push/splice触发Vue响应式追踪导致长时间运行后UI阻塞
// 数值卡片仍用响应式 latestData，保持实时更新；图表数据仅在rAF中手动读取渲染
let chartData = []
const dataPointsCount = ref(0)  // 仅用于状态栏显示曲线点数
// 首页曲线默认只显示这三个关键指标（均在页面保留点位白名单内）
const DEFAULT_CHART_POINTS = ['实时电流', '电机转速', '打磨力']
// 数据监控页仅保留以下7个关键指标卡片；其余点位后端继续正常采集，历史数据页仍可查询
const VISIBLE_POINTS = ['电源电压', '实时电流', '电机转速', '打磨力', '切割力', '线速度', '打磨次数']
const visibleNames = ref([...DEFAULT_CHART_POINTS])
const chartMode = ref('raw')  // 'normalized' 归一化总览 | 'raw' 原始值多Y轴（默认原始值，Y轴直接显示实际值）
const focusedPoint = ref(null)       // 单变量详情，null表示总览
const CHART_WINDOW_MS = 10 * 60 * 1000  // 实时曲线只保留最近10分钟数据
const MAX_POINTS = 20000  // 兜底最大点数（50ms间隔约16分钟），防止极端情况内存溢出
const DISPLAY_MAX_POINTS = 1500  // 图表渲染时降采样到此点数，减少每帧map开销

// ===== 性能优化：WS消息批处理 =====
// 高频WS消息（如50ms间隔）每条都触发响应式更新和数组操作会导致UI卡顿。
// 改为消息先缓存，每100ms批量处理一次，大幅减少Vue响应式触发和DOM更新次数。
let messageBuffer = []
let latestRawData = null
let batchTimer = null
const BATCH_INTERVAL_MS = 100  // 批量处理间隔，10fps的数字更新对人眼已足够流畅

// 图表渲染降采样：10分钟完整数据约12000点，显示时抽稀到2000点，
// 每帧map开销从十几万次降到几万次，CPU占用大幅降低
function getDisplayData() {
  if (chartData.length <= DISPLAY_MAX_POINTS) return chartData
  const step = Math.ceil(chartData.length / DISPLAY_MAX_POINTS)
  const result = []
  for (let i = 0; i < chartData.length; i += step) {
    result.push(chartData[i])
  }
  return result
}

// 图表重绘节流：150ms定时器（约7fps），趋势曲线足够流畅，
// 避免高频重绘阻塞UI线程导致数值卡片DOM更新被推迟
let chartUpdateTimer = null
let lastVisibleKey = null  // 记录上一次曲线选择，用于判断是否需要全量更新
function scheduleChartUpdate() {
  if (chartUpdateTimer !== null) return
  chartUpdateTimer = setTimeout(() => {
    chartUpdateTimer = null
    updateChart()
  }, 150)
}

// 仅显示白名单内的启用数据点，顺序固定为 VISIBLE_POINTS 定义的顺序（连续采集模式，无触发信号）
const displayPoints = computed(() => {
  const enabled = allPoints.value.filter(p => p.enabled === 1)
  return VISIBLE_POINTS
    .map(name => enabled.find(p => p.name === name))
    .filter(Boolean)
    .map((p, idx) => ({ ...p, color: COLORS[idx % COLORS.length] }))
})

function formatValue(val) {
  if (val === undefined || val === null) return '--'
  if (typeof val === 'number' && !Number.isInteger(val)) return val.toFixed(4)
  return val
}
// 点击卡片：切换单变量详情 / 返回总览
function toggleFocus(name) {
  focusedPoint.value = focusedPoint.value === name ? null : name
  lastVisibleKey = null  // 强制全量更新
  scheduleChartUpdate()
}
// 模式切换时强制全量更新
function onModeChange() {
  lastVisibleKey = null
  scheduleChartUpdate()
}
// 归一化数据：每个变量在当前窗口内缩放到0~1，便于对比变化趋势
function normalizeData(displayData, fields) {
  const result = {}
  fields.forEach(f => {
    const vals = displayData.map(p => p.values[f.name] ?? 0)
    let min = Infinity, max = -Infinity
    vals.forEach(v => { if (v < min) min = v; if (v > max) max = v })
    const range = max - min || 1
    result[f.name] = vals.map(v => (v - min) / range)
  })
  return result
}

async function loadPoints() {
  try {
    const pts = await request.get('/plc/points')
    allPoints.value = pts
    // 曲线默认只显示三个关键指标；若后端缺少某个点，则回退为显示所有启用点
    const existingNames = displayPoints.value.map(p => p.name)
    const defaults = DEFAULT_CHART_POINTS.filter(n => existingNames.includes(n))
    visibleNames.value = defaults.length > 0 ? defaults : existingNames
  } catch (e) {
    console.error('加载数据点失败', e)
  }
}

function buildYAxis(displayData) {
  const fields = displayPoints.value.filter(p => visibleNames.value.includes(p.name))
  const yAxes = []
  const series = []
  fields.forEach((field, idx) => {
    const side = idx % 2 === 0 ? 'left' : 'right'
    const offset = Math.floor(idx / 2) * 60
    yAxes.push({
      type: 'value',
      name: field.name,
      position: side,
      offset: offset,
      nameTextStyle: { color: field.color, fontSize: 12, padding: [0, 0, 0, 0] },
      axisLine: { show: true, lineStyle: { color: field.color, width: 1.5 } },
      axisLabel: {
        color: field.color,
        fontSize: 11,
        // 让刻度值清晰易读：小数保留2位，大数简化
        formatter: function(val) {
          if (Math.abs(val) >= 10000) return (val / 1000).toFixed(1) + 'k'
          if (typeof val === 'number' && !Number.isInteger(val)) return val.toFixed(2)
          return val
        }
      },
      splitLine: { show: idx === 0, lineStyle: { color: 'rgba(255,255,255,0.06)' } },
      // 不设自定义min/max，让ECharts自动计算整齐的刻度间隔（如0,5,10,15），
      // 这样Y轴刻度能直观反映曲线实际值
      scale: true
    })
    series.push({
      name: field.name,
      type: 'line',
      yAxisIndex: idx,
      data: displayData.map(p => [p.time, p.values[field.name] ?? 0]),
      smooth: false,
      symbol: 'none',
      lineStyle: { width: 1.5, color: field.color },
      emphasis: { focus: 'series' },
      large: true,
      largeThreshold: 2000
    })
  })
  return { yAxes, series }
}

function updateChart() {
  if (!chart) return
  const displayData = getDisplayData()

  // 确定当前显示的字段列表
  let fields
  if (focusedPoint.value) {
    fields = displayPoints.value.filter(p => p.name === focusedPoint.value)
  } else {
    fields = displayPoints.value.filter(p => visibleNames.value.includes(p.name))
  }
  if (fields.length === 0) return

  const isSingle = focusedPoint.value !== null
  const isNormalized = chartMode.value === 'normalized' && !isSingle
  // 显示状态key：模式 + 聚焦变量 + 可见曲线
  const currentKey = `${chartMode.value}|${focusedPoint.value || ''}|${visibleNames.value.join('|')}`

  // 构建tooltip formatter（归一化模式下value[2]是真实值，其他模式value[1]是真实值）
  const tooltipFormatter = function(params) {
    let html = `<div style="font-size:12px">${params[0]?.axisValue || ''}</div>`
    params.forEach(p => {
      const rawVal = p.value.length > 2 ? p.value[2] : p.value[1]
      const displayVal = (typeof rawVal === 'number' && !Number.isInteger(rawVal)) ? rawVal.toFixed(4) : rawVal
      html += `<div style="display:flex;justify-content:space-between;gap:12px">
        <span style="color:${p.color}">${p.marker}${p.seriesName}</span>
        <span>${displayVal}</span>
      </div>`
    })
    return html
  }

  if (currentKey !== lastVisibleKey) {
    // 结构变化，全量更新
    lastVisibleKey = currentKey

    let yAxes, series
    if (isSingle) {
      // 单变量详情：单Y轴，真实值，带面积填充
      const f = fields[0]
      yAxes = [{
        type: 'value',
        name: f.name,
        nameTextStyle: { color: f.color, fontSize: 13 },
        axisLine: { show: true, lineStyle: { color: f.color, width: 1.5 } },
        axisLabel: {
          color: f.color,
          fontSize: 12,
          formatter: function(val) {
            if (Math.abs(val) >= 10000) return (val / 1000).toFixed(1) + 'k'
            if (typeof val === 'number' && !Number.isInteger(val)) return val.toFixed(2)
            return val
          }
        },
        splitLine: { lineStyle: { color: 'rgba(255,255,255,0.06)' } },
        scale: true
      }]
      series = [{
        name: f.name,
        type: 'line',
        yAxisIndex: 0,
        data: displayData.map(p => [p.time, p.values[f.name] ?? 0]),
        smooth: false,
        symbol: 'none',
        lineStyle: { width: 2, color: f.color },
        areaStyle: { color: { type: 'linear', x: 0, y: 0, x2: 0, y2: 1, colorStops: [{ offset: 0, color: f.color + '40' }, { offset: 1, color: f.color + '00' }] } },
        emphasis: { focus: 'series' }
      }]
    } else if (isNormalized) {
      // 归一化总览：单Y轴0~1，所有曲线归一化，tooltip显示真实值
      const normalized = normalizeData(displayData, fields)
      yAxes = [{
        type: 'value',
        name: '归一化(0~1)',
        min: 0,
        max: 1,
        nameTextStyle: { color: '#8fa3b8', fontSize: 11 },
        axisLine: { lineStyle: { color: '#2a3a4d' } },
        axisLabel: { color: '#8fa3b8', fontSize: 10 },
        splitLine: { lineStyle: { color: 'rgba(255,255,255,0.05)' } }
      }]
      series = fields.map(f => ({
        name: f.name,
        type: 'line',
        yAxisIndex: 0,
        data: displayData.map((p, i) => [p.time, normalized[f.name][i], p.values[f.name] ?? 0]),
        smooth: false,
        symbol: 'none',
        lineStyle: { width: 1.5, color: f.color },
        emphasis: { focus: 'series' },
        large: true,
        largeThreshold: 1500
      }))
    } else {
      // 原始值模式：多Y轴
      const result = buildYAxis(displayData)
      yAxes = result.yAxes
      series = result.series
    }

    chart.setOption({
      legend: {
        data: fields.map(p => p.name),
        textStyle: { color: '#8fa3b8' },
        top: 5,
        type: 'scroll',
        show: !isSingle
      },
      grid: { left: isSingle ? 60 : 170, right: isSingle ? 40 : 100, top: 50, bottom: 60 },
      xAxis: {
        type: 'category',
        data: displayData.map(p => p.time),
        axisLine: { lineStyle: { color: '#2a3a4d' } },
        axisLabel: { color: '#8fa3b8', fontSize: 10 },
        splitLine: { show: false }
      },
      yAxis: yAxes,
      series: series,
      dataZoom: [
        { type: 'inside', xAxisIndex: 0, start: 0, end: 100, zoomOnMouseWheel: true, moveOnMouseMove: true },
        { type: 'slider', xAxisIndex: 0, start: 0, end: 100, height: 18, bottom: 12, borderColor: '#2a3a4d', backgroundColor: 'rgba(15, 25, 35, 0.6)', fillerColor: 'rgba(79, 195, 247, 0.15)', handleStyle: { color: '#4fc3f7', borderColor: '#4fc3f7' }, textStyle: { color: '#8fa3b8', fontSize: 10 } }
      ],
      tooltip: {
        trigger: 'axis',
        backgroundColor: 'rgba(26, 39, 54, 0.95)',
        borderColor: '#2a3a4d',
        textStyle: { color: '#e8eef4' },
        formatter: tooltipFormatter
      }
    }, { lazyUpdate: true })
  } else {
    // 增量更新：只更新数据
    const times = displayData.map(p => p.time)
    let seriesData
    if (isSingle) {
      const f = fields[0]
      seriesData = [{ name: f.name, data: displayData.map(p => [p.time, p.values[f.name] ?? 0]) }]
    } else if (isNormalized) {
      const normalized = normalizeData(displayData, fields)
      seriesData = fields.map(f => ({
        name: f.name,
        data: displayData.map((p, i) => [p.time, normalized[f.name][i], p.values[f.name] ?? 0])
      }))
    } else {
      seriesData = fields.map(f => ({
        name: f.name,
        data: displayData.map(p => [p.time, p.values[f.name] ?? 0])
      }))
    }
    chart.setOption({
      xAxis: { data: times },
      series: seriesData
    }, { lazyUpdate: true })
  }
}

function handleWsMessage(data) {
  // 高频WS消息不再逐条处理，而是缓存后批量处理，避免每条消息都触发
  // Vue响应式更新（40+数据卡片）和数组操作导致UI线程阻塞
  latestRawData = data
  messageBuffer.push(data)
  if (batchTimer === null) {
    batchTimer = setTimeout(processBatch, BATCH_INTERVAL_MS)
  }
}

function processBatch() {
  batchTimer = null
  if (messageBuffer.length === 0) return

  const buffered = messageBuffer
  messageBuffer = []
  const now = Date.now()

  // 1. 用最新一条消息更新卡片显示和连接状态（每100ms最多一次）
  const latest = latestRawData
  if (latest) {
    if (typeof latest._plc_connected === 'boolean') {
      connected.value = latest._plc_connected
    }
    latestData.value = latest
  }

  // 2. 批量推入图表数据
  const points = displayPoints.value
  for (let i = 0; i < buffered.length; i++) {
    const data = buffered[i]
    const time = data.timestamp ? data.timestamp.split(' ')[1] : new Date().toLocaleTimeString('zh-CN', { hour12: false })
    const values = {}
    for (let j = 0; j < points.length; j++) {
      const p = points[j]
      values[p.name] = data[p.name] ?? 0
    }
    chartData.push({ time, ts: now, values })
  }

  // 3. 按10分钟时间窗口清理过期数据
  const cutoff = now - CHART_WINDOW_MS
  let expireCount = 0
  while (expireCount < chartData.length && chartData[expireCount].ts < cutoff) {
    expireCount++
  }
  if (expireCount > 0) {
    chartData.splice(0, expireCount)
  }
  // 兜底：超过最大点数时截断
  if (chartData.length > MAX_POINTS) {
    chartData.splice(0, chartData.length - MAX_POINTS)
  }

  // 4. 更新曲线点数显示
  dataPointsCount.value = chartData.length

  // 5. 触发图表重绘（内部已有150ms节流）
  scheduleChartUpdate()
}

function clearData() {
  chartData = []
  dataPointsCount.value = 0
  scheduleChartUpdate()
}

function initChart() {
  chart = echarts.init(chartRef.value, 'dark')
  chart.setOption({
    backgroundColor: 'transparent',
    legend: { textStyle: { color: '#8fa3b8' }, top: 5, type: 'scroll' },
    grid: { left: 170, right: 100, top: 50, bottom: 40 },
    tooltip: { trigger: 'axis' }
  })
  window.addEventListener('resize', handleResize)
}

function handleResize() {
  chart && chart.resize()
}

watch(visibleNames, () => {
  scheduleChartUpdate()
})

async function loadStats() {
  try {
    const res = await request.get('/health')
    actualInterval.value = res.actual_interval_ms || 0
    readElapsed.value = res.read_elapsed_ms || 0
    // 用健康检查的连接状态兜底（WS 断连或未携带状态时仍可正确反映）
    if (typeof res.plc_connected === 'boolean') {
      connected.value = res.plc_connected
    }
  } catch (e) {
    // 静默失败
  }
}

onMounted(async () => {
  await loadPoints()
  initChart()
  const wsUrl = (import.meta.env.VITE_WS_BASE || '/ws') + '/realtime'
  ws = new WsClient(wsUrl, handleWsMessage)
  ws.connect()
  loadStats()
  statsTimer = setInterval(loadStats, 2000)
})

onUnmounted(() => {
  ws && ws.close()
  if (statsTimer) clearInterval(statsTimer)
  if (batchTimer !== null) {
    clearTimeout(batchTimer)
    batchTimer = null
  }
  if (chartUpdateTimer !== null) {
    clearTimeout(chartUpdateTimer)
    chartUpdateTimer = null
  }
  window.removeEventListener('resize', handleResize)
  chart && chart.dispose()
})
</script>

<style scoped lang="scss">
.dashboard {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.data-cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(140px, 1fr));
  gap: 12px;
}
.data-card {
  background: var(--bg-card);
  border: 1px solid var(--border-color);
  border-left: 3px solid;
  border-radius: 8px;
  padding: 12px 16px;
  transition: transform 0.2s, box-shadow 0.2s;
  cursor: pointer;
  &:hover { transform: translateY(-2px); }
  &.card-focused {
    box-shadow: 0 0 12px rgba(79, 195, 247, 0.4);
    border-color: #4fc3f7 !important;
    background: rgba(79, 195, 247, 0.08);
  }
}
.card-label {
  font-size: 12px;
  color: var(--text-secondary);
  margin-bottom: 6px;
}
.card-value {
  font-size: 22px;
  font-weight: 600;
  font-family: 'Consolas', monospace;
}
.chart-section {
  background: var(--bg-card);
  border: 1px solid var(--border-color);
  border-radius: 8px;
  padding: 16px;
}
.section-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
  h3 { margin: 0; font-size: 16px; color: var(--text-primary); }
}
.chart-controls {
  display: flex;
  gap: 10px;
  align-items: center;
}
.chart-container {
  width: 100%;
  height: 480px;
}
.status-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0;
  background: linear-gradient(135deg, #1a2736 0%, #0f1923 100%);
  border: 1px solid var(--border-color);
  border-left: 3px solid var(--accent-color);
  border-radius: 8px;
  padding: 14px 20px;
  transition: all 0.3s ease;

  &.status-disconnected {
    border-left-color: var(--danger);
    background: linear-gradient(135deg, rgba(244, 67, 54, 0.1) 0%, #0f1923 100%);
    box-shadow: inset 0 0 30px rgba(244, 67, 54, 0.05);
  }
}
.status-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 4px 16px;
}
.status-label {
  font-size: 13px;
  color: var(--text-secondary);
  white-space: nowrap;
}
.status-divider {
  width: 1px;
  height: 28px;
  background: var(--border-color);
  flex-shrink: 0;
}
.status-dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #f44336;
  margin-right: 6px;
  vertical-align: middle;

  &.active {
    background: #4caf50;
    box-shadow: 0 0 6px #4caf50;
    animation: pulse 1.5s ease-in-out infinite;
  }
}
.stat-value {
  font-family: 'Consolas', monospace;
  font-weight: 600;
  color: #4fc3f7;
  font-size: 15px;
}
@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.4; }
}
</style>
