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

    <!-- 双轮廓回放区 -->
    <div class="viewer-body">
      <el-button class="nav-arrow nav-arrow-left" circle :disabled="atHead" @click="prev">
        <el-icon><ArrowLeft /></el-icon>
      </el-button>

      <div class="profile-panel">
        <div class="panel-title">检测前（原始轮廓 RawEC）</div>
        <div class="panel-canvas">
          <div ref="beforeChartRef" class="chart-box"></div>
          <div v-if="!currentRecord" class="panel-empty">
            <el-icon class="empty-icon"><TrendCharts /></el-icon>
            <span class="empty-text">暂无检测记录</span>
          </div>
        </div>
      </div>

      <div class="panel-divider"></div>

      <div class="profile-panel">
        <div class="panel-title">检测后（修正轮廓 DealEC）</div>
        <div class="panel-canvas">
          <div ref="afterChartRef" class="chart-box"></div>
          <div v-if="!currentRecord" class="panel-empty">
            <el-icon class="empty-icon"><TrendCharts /></el-icon>
            <span class="empty-text">暂无检测记录</span>
          </div>
        </div>
      </div>

      <el-button class="nav-arrow nav-arrow-right" circle :disabled="atTail" @click="next">
        <el-icon><ArrowRight /></el-icon>
      </el-button>
    </div>
  </div>
</template>

<script setup>
import { ref, watch, onMounted, onUnmounted, nextTick } from 'vue'
import * as echarts from 'echarts'
import { ArrowLeft, ArrowRight, TrendCharts } from '@element-plus/icons-vue'
import { useRecordBrowser } from '@/composables/useRecordBrowser'
import { recordFileUrl } from '@/api'

defineOptions({ name: 'Profile25D' })

const {
  records, currentIndex, currentRecord, wsConnected, stickToTail,
  atHead, atTail, prev, next, jumpLatest
} = useRecordBrowser('profile25d')

const beforeChartRef = ref(null)
const afterChartRef = ref(null)
let beforeChart = null
let afterChart = null
let loadToken = 0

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

function baseOption(title) {
  return {
    animation: false,
    backgroundColor: 'transparent',
    grid: { left: 64, right: 28, top: 36, bottom: 56 },
    tooltip: {
      trigger: 'axis',
      backgroundColor: 'rgba(15,23,42,0.92)',
      borderColor: '#334155',
      textStyle: { color: '#e2e8f0' },
      valueFormatter: (v) => (v == null ? '-' : Number(v).toFixed(3))
    },
    xAxis: {
      type: 'category',
      name: '采样点',
      nameTextStyle: { color: '#94a3b8' },
      axisLine: { lineStyle: { color: '#334155' } },
      axisLabel: { color: '#94a3b8' },
      splitLine: { show: false },
      data: []
    },
    yAxis: {
      type: 'value',
      scale: true,
      name: '轮廓值',
      nameTextStyle: { color: '#94a3b8' },
      axisLine: { lineStyle: { color: '#334155' } },
      axisLabel: { color: '#94a3b8' },
      splitLine: { lineStyle: { color: '#1e293b' } }
    },
    dataZoom: [
      { type: 'inside', throttle: 40 },
      { type: 'slider', height: 18, bottom: 16, borderColor: '#334155',
        textStyle: { color: '#94a3b8' }, background: 'rgba(15,23,42,0.4)' }
    ],
    series: [{
      name: title,
      type: 'line',
      showSymbol: false,
      sampling: 'lttb',
      large: true,
      lineStyle: { width: 1.2 },
      data: []
    }]
  }
}

function setSeries(chart, color, values) {
  if (!chart) return
  chart.setOption({
    xAxis: { data: values.map((_, i) => i) },
    series: [{ name: '轮廓值', itemStyle: { color }, lineStyle: { width: 1.2, color }, data: values }]
  })
}

async function loadRecord(record) {
  const token = ++loadToken
  if (!record) {
    setSeries(beforeChart, '#38bdf8', [])
    setSeries(afterChart, '#34d399', [])
    return
  }
  beforeChart && beforeChart.showLoading('dark', { text: '加载轮廓…', maskColor: 'rgba(11,18,32,0.7)' })
  afterChart && afterChart.showLoading('dark', { text: '加载轮廓…', maskColor: 'rgba(11,18,32,0.7)' })
  try {
    const tasks = [
      record.before_rel ? fetch(recordFileUrl('profile25d', record.before_rel)).then((r) => r.ok ? r.text() : '') : '',
      record.after_rel ? fetch(recordFileUrl('profile25d', record.after_rel)).then((r) => r.ok ? r.text() : '') : ''
    ]
    const [rawText, dealText] = await Promise.all(tasks)
    if (token !== loadToken) return // 切换记录产生了新请求，旧结果丢弃
    setSeries(beforeChart, '#38bdf8', parseSeries(rawText))
    setSeries(afterChart, '#34d399', parseSeries(dealText))
  } finally {
    if (token === loadToken) {
      beforeChart && beforeChart.hideLoading()
      afterChart && afterChart.hideLoading()
    }
  }
}

function handleResize() {
  beforeChart && beforeChart.resize()
  afterChart && afterChart.resize()
}

onMounted(async () => {
  await nextTick()
  beforeChart = echarts.init(beforeChartRef.value, 'dark')
  afterChart = echarts.init(afterChartRef.value, 'dark')
  beforeChart.setOption(baseOption('原始轮廓'))
  afterChart.setOption(baseOption('修正轮廓'))
  window.addEventListener('resize', handleResize)
  // 首屏记录可能在图表初始化前已就绪，主动加载一次兜底
  if (currentRecord.value) loadRecord(currentRecord.value)
})

onUnmounted(() => {
  window.removeEventListener('resize', handleResize)
  beforeChart && beforeChart.dispose()
  afterChart && afterChart.dispose()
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
.viewer-body {
  position: relative;
  flex: 1;
  display: flex;
  align-items: stretch;
  min-height: 0;
}
.profile-panel {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
  background: #0b1220;
}
.panel-title {
  height: 40px;
  line-height: 40px;
  padding: 0 16px;
  font-size: 14px;
  font-weight: 600;
  letter-spacing: 1px;
  color: #cbd5e1;
  background: #16233b;
  border-bottom: 1px solid #1e293b;
}
.panel-canvas {
  position: relative;
  flex: 1;
  min-height: 0;
}
.chart-box {
  position: absolute;
  inset: 0;
}
.panel-divider {
  width: 2px;
  background: #1e293b;
  flex: none;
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
