<template>
  <div class="profile-page">
    <!-- 顶部工具条 -->
    <div class="page-header">
      <div class="header-left">
        <span class="page-title">2.5D激光轮廓</span>
        <span class="ws-dot" :class="{ online: wsConnected }" :title="wsConnected ? '实时推送已连接' : '实时推送未连接'"></span>
      </div>
      <div class="record-meta">
        <span class="meta-item">检测记录：<b>{{ records.length ? currentIndex + 1 : '-' }} / {{ records.length || '-' }}</b></span>
        <span class="meta-item" v-if="currentRecord">程序号：<b>{{ currentRecord.program_num || '-' }}</b></span>
        <span class="meta-item">采集时间：<b>{{ currentRecord ? formatTime(currentRecord.id) : '-' }}</b></span>
        <el-button v-if="!stickToTail" size="small" type="primary" plain @click="jumpLatest">回到最新</el-button>
      </div>
    </div>

    <!-- 测量结果指标卡 -->
    <div class="metric-bar">
      <div class="metric-card">
        <div class="metric-label">对齐采样点</div>
        <div class="metric-value">{{ metrics.count || '-' }}</div>
      </div>
      <div class="metric-card">
        <div class="metric-label">最大绝对偏差</div>
        <div class="metric-value warn">{{ fmt(metrics.maxAbs) }}</div>
      </div>
      <div class="metric-card">
        <div class="metric-label">平均绝对偏差</div>
        <div class="metric-value">{{ fmt(metrics.meanAbs) }}</div>
      </div>
      <div class="metric-card">
        <div class="metric-label">均方根偏差 RMSE</div>
        <div class="metric-value">{{ fmt(metrics.rmse) }}</div>
      </div>
      <div class="metric-card">
        <div class="metric-label">偏差范围（min ~ max）</div>
        <div class="metric-value range">{{ metrics.count ? fmt(metrics.minD) + ' ~ ' + fmt(metrics.maxD) : '-' }}</div>
      </div>
      <div class="metric-hint">偏差 = 加工后检测值 − 加工前扫描值，按采样序号逐点对齐（轮廓单位）</div>
    </div>

    <!-- 叠加对比回放区 -->
    <div class="viewer-body">
      <el-button class="nav-arrow nav-arrow-left" circle :disabled="atHead" @click="prev">
        <el-icon><ArrowLeft /></el-icon>
      </el-button>

      <div class="profile-panel">
        <div ref="chartRef" class="chart-box"></div>
        <div v-if="!currentRecord" class="panel-empty">
          <el-icon class="empty-icon"><TrendCharts /></el-icon>
          <span class="empty-text">暂无检测记录</span>
        </div>
      </div>

      <el-button class="nav-arrow nav-arrow-right" circle :disabled="atTail" @click="next">
        <el-icon><ArrowRight /></el-icon>
      </el-button>
    </div>
  </div>
</template>

<script setup>
import { ref, watch, onMounted, onUnmounted, nextTick, reactive } from 'vue'
import * as echarts from 'echarts'
import { ArrowLeft, ArrowRight, TrendCharts } from '@element-plus/icons-vue'
import { useRecordBrowser } from '@/composables/useRecordBrowser'
import { recordFileUrl } from '@/api'

defineOptions({ name: 'Profile25D' })

const {
  records, currentIndex, currentRecord, wsConnected, stickToTail,
  atHead, atTail, prev, next, jumpLatest
} = useRecordBrowser('profile25d')

const chartRef = ref(null)
let chart = null
let loadToken = 0

const metrics = reactive({ count: 0, maxAbs: 0, meanAbs: 0, rmse: 0, minD: 0, maxD: 0 })

function fmt(v) {
  return v == null || Number.isNaN(v) ? '-' : Number(v).toFixed(3)
}

function formatTime(id) {
  // SrlinkDataEC_ 前缀去掉，时间戳内冒号保留
  return String(id).replace(/^SrlinkDataEC_/, '')
}

// Srlink CSV：vector<vector<int>> 落盘，逗号分隔、多行；展平为数值序列
function parseSeries(text) {
  const out = []
  text.split(/[\r\n,]+/).forEach((token) => {
    const v = parseFloat(token)
    if (Number.isFinite(v)) out.push(v)
  })
  return out
}

// 加工前后按采样序号逐点对齐，计算偏差与测量指标
function calcMetrics(before, after) {
  const n = Math.min(before.length, after.length)
  let sumAbs = 0
  let sumSq = 0
  let maxAbs = 0
  let minD = Infinity
  let maxD = -Infinity
  for (let i = 0; i < n; i++) {
    const d = after[i] - before[i]
    const ad = Math.abs(d)
    sumAbs += ad
    sumSq += d * d
    if (ad > maxAbs) maxAbs = ad
    if (d < minD) minD = d
    if (d > maxD) maxD = d
  }
  return {
    count: n,
    maxAbs,
    meanAbs: n ? sumAbs / n : 0,
    rmse: n ? Math.sqrt(sumSq / n) : 0,
    minD: n ? minD : 0,
    maxD: n ? maxD : 0
  }
}

function buildOption() {
  return {
    animation: false,
    backgroundColor: 'transparent',
    legend: {
      top: 8,
      textStyle: { color: '#cbd5e1' },
      data: ['加工前扫描 RawEC', '加工后检测 DealEC', '逐点偏差']
    },
    tooltip: {
      trigger: 'axis',
      backgroundColor: 'rgba(15,23,42,0.92)',
      borderColor: '#334155',
      textStyle: { color: '#e2e8f0' },
      valueFormatter: (v) => (v == null ? '-' : Number(v).toFixed(3))
    },
    axisPointer: { link: [{ xAxisIndex: 'all' }] },
    grid: [
      { left: 64, right: 28, top: 44, height: '52%' },
      { left: 64, right: 28, top: '72%', height: '16%' }
    ],
    xAxis: [
      {
        type: 'category',
        name: '采样点',
        nameTextStyle: { color: '#94a3b8' },
        axisLine: { lineStyle: { color: '#334155' } },
        axisLabel: { color: '#94a3b8' },
        splitLine: { show: false },
        data: [],
        gridIndex: 0
      },
      {
        type: 'category',
        name: '采样点',
        nameTextStyle: { color: '#94a3b8' },
        axisLine: { lineStyle: { color: '#334155' } },
        axisLabel: { color: '#94a3b8' },
        splitLine: { show: false },
        data: [],
        gridIndex: 1
      }
    ],
    yAxis: [
      {
        type: 'value',
        scale: true,
        name: '轮廓值',
        nameTextStyle: { color: '#94a3b8' },
        axisLine: { lineStyle: { color: '#334155' } },
        axisLabel: { color: '#94a3b8' },
        splitLine: { lineStyle: { color: '#1e293b' } },
        gridIndex: 0
      },
      {
        type: 'value',
        scale: true,
        name: '偏差',
        nameTextStyle: { color: '#94a3b8' },
        axisLine: { lineStyle: { color: '#334155' } },
        axisLabel: { color: '#94a3b8' },
        splitLine: { lineStyle: { color: '#1e293b' } },
        gridIndex: 1
      }
    ],
    dataZoom: [
      { type: 'inside', xAxisIndex: [0, 1], throttle: 40 },
      {
        type: 'slider', xAxisIndex: [0, 1], height: 18, bottom: 14,
        borderColor: '#334155', textStyle: { color: '#94a3b8' },
        background: 'rgba(15,23,42,0.4)'
      }
    ],
    series: [
      {
        name: '加工前扫描 RawEC',
        type: 'line',
        xAxisIndex: 0,
        yAxisIndex: 0,
        showSymbol: false,
        sampling: 'lttb',
        large: true,
        lineStyle: { width: 1.4, color: '#38bdf8' },
        itemStyle: { color: '#38bdf8' },
        data: []
      },
      {
        name: '加工后检测 DealEC',
        type: 'line',
        xAxisIndex: 0,
        yAxisIndex: 0,
        showSymbol: false,
        sampling: 'lttb',
        large: true,
        lineStyle: { width: 1.4, color: '#34d399' },
        itemStyle: { color: '#34d399' },
        data: []
      },
      {
        name: '逐点偏差',
        type: 'line',
        xAxisIndex: 1,
        yAxisIndex: 1,
        showSymbol: false,
        sampling: 'lttb',
        large: true,
        lineStyle: { width: 1.1, color: '#f59e0b' },
        itemStyle: { color: '#f59e0b' },
        markLine: {
          symbol: 'none',
          silent: true,
          lineStyle: { color: '#f87171', type: 'dashed', width: 1 },
          label: { color: '#f87171', formatter: '零偏差' },
          data: [{ yAxis: 0 }]
        },
        data: []
      }
    ]
  }
}

function renderEmpty() {
  Object.assign(metrics, { count: 0, maxAbs: 0, meanAbs: 0, rmse: 0, minD: 0, maxD: 0 })
  if (!chart) return
  chart.setOption({
    xAxis: [{ data: [] }, { data: [] }],
    series: [{ data: [] }, { data: [] }, { data: [] }]
  })
}

async function loadRecord(record) {
  const token = ++loadToken
  if (!record) {
    renderEmpty()
    return
  }
  chart && chart.showLoading('dark', { text: '加载轮廓…', maskColor: 'rgba(11,18,32,0.7)' })
  try {
    const tasks = [
      record.before_rel ? fetch(recordFileUrl('profile25d', record.before_rel)).then((r) => r.ok ? r.text() : '') : '',
      record.after_rel ? fetch(recordFileUrl('profile25d', record.after_rel)).then((r) => r.ok ? r.text() : '') : ''
    ]
    const [rawText, dealText] = await Promise.all(tasks)
    if (token !== loadToken) return // 切换记录产生了新请求，旧结果丢弃
    const before = parseSeries(rawText)
    const after = parseSeries(dealText)
    const m = calcMetrics(before, after)
    Object.assign(metrics, m)
    const n = m.count
    const idx = Array.from({ length: n }, (_, i) => i)
    const diff = new Array(n)
    for (let i = 0; i < n; i++) diff[i] = after[i] - before[i]
    chart.setOption({
      xAxis: [{ data: idx }, { data: idx }],
      series: [
        { data: before.slice(0, n) },
        { data: after.slice(0, n) },
        { data: diff }
      ]
    })
  } finally {
    if (token === loadToken) chart && chart.hideLoading()
  }
}

function handleResize() {
  chart && chart.resize()
}

onMounted(async () => {
  await nextTick()
  chart = echarts.init(chartRef.value, 'dark')
  chart.setOption(buildOption())
  window.addEventListener('resize', handleResize)
  // 首屏记录可能在图表初始化前已就绪，主动加载一次兜底
  if (currentRecord.value) loadRecord(currentRecord.value)
})

onUnmounted(() => {
  window.removeEventListener('resize', handleResize)
  chart && chart.dispose()
})

watch(currentRecord, (record) => { loadRecord(record) }, { immediate: false })
</script>

<style scoped>
.profile-page {
  margin: -20px;
  height: calc(100vh - 60px);
  display: flex;
  flex-direction: column;
  background: #0f172a;
  overflow: hidden;
}
.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 20px;
  background: #111c2e;
  border-bottom: 1px solid #1e293b;
  flex-shrink: 0;
}
.header-left {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-shrink: 0;
}
.page-title {
  font-size: 18px;
  font-weight: 600;
  color: #f8fafc;
  white-space: nowrap;
}
.ws-dot {
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: #64748b;
}
.ws-dot.online {
  background: #22c55e;
  box-shadow: 0 0 6px rgba(34, 197, 94, 0.7);
}
.record-meta {
  display: flex;
  align-items: center;
  gap: 28px;
  font-size: 13px;
  color: #94a3b8;
  white-space: nowrap;
  flex-shrink: 0;
}
.record-meta b {
  color: #e2e8f0;
  font-weight: 600;
}
.metric-bar {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 20px;
  background: #0b1220;
  border-bottom: 1px solid #1e293b;
  flex-shrink: 0;
  overflow-x: auto;
}
.metric-card {
  min-width: 132px;
  padding: 8px 14px;
  background: #111c2e;
  border: 1px solid #1e293b;
  border-radius: 8px;
}
.metric-label {
  font-size: 12px;
  color: #7c8da3;
  margin-bottom: 4px;
  white-space: nowrap;
}
.metric-value {
  font-size: 18px;
  font-weight: 700;
  color: #e2e8f0;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.metric-value.warn {
  color: #fbbf24;
}
.metric-value.range {
  font-size: 15px;
}
.metric-hint {
  font-size: 12px;
  color: #5b6b82;
  margin-left: 8px;
  white-space: nowrap;
}
.viewer-body {
  position: relative;
  flex: 1;
  display: flex;
  align-items: stretch;
  min-height: 0;
}
.profile-panel {
  flex: 1;
  position: relative;
  min-width: 0;
  background: #0b1220;
}
.chart-box {
  position: absolute;
  inset: 0;
}
.panel-empty {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  color: #64748b;
  pointer-events: none;
}
.empty-icon {
  font-size: 56px;
  color: #5b6b82;
}
.empty-text {
  font-size: 14px;
  color: #7c8da3;
}
.nav-arrow {
  position: absolute;
  top: 50%;
  transform: translateY(-50%);
  z-index: 5;
  width: 46px;
  height: 46px;
  font-size: 20px;
  background: rgba(30, 41, 59, 0.85);
  border: 1px solid #334155;
  color: #e2e8f0;
}
.nav-arrow:hover:not(:disabled) {
  background: #2563eb;
  border-color: #2563eb;
  color: #fff;
}
.nav-arrow:disabled {
  background: rgba(30, 41, 59, 0.9);
  border-color: #2a3a52;
  color: #5b6b82;
  opacity: 1;
}
.nav-arrow-left {
  left: 16px;
}
.nav-arrow-right {
  right: 16px;
}
</style>
