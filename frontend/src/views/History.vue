<template>
  <div class="history-page">
    <!-- 查询条件 -->
    <el-card class="query-card">
      <el-form :inline="true" :model="queryForm">
        <el-form-item label="开始时间">
          <el-date-picker
            v-model="queryForm.start"
            type="datetime"
            placeholder="选择开始时间"
            value-format="YYYY-MM-DDTHH:mm:ss"
            style="width: 220px"
          />
        </el-form-item>
        <el-form-item label="结束时间">
          <el-date-picker
            v-model="queryForm.end"
            type="datetime"
            placeholder="选择结束时间"
            value-format="YYYY-MM-DDTHH:mm:ss"
            style="width: 220px"
          />
        </el-form-item>
        <el-form-item label="数据字段">
          <el-select v-model="queryForm.fields" multiple placeholder="全部字段" style="width: 280px">
            <el-option v-for="f in fieldList" :key="f.key" :label="f.name" :value="f.key" />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="queryData" :loading="loading">
            <el-icon><Search /></el-icon> 查询
          </el-button>
          <el-button @click="queryToday" :loading="loading">
            <el-icon><Calendar /></el-icon> 当日数据
          </el-button>
          <el-button @click="queryLastHour" :loading="loading">
            <el-icon><Timer /></el-icon> 最近一小时
          </el-button>
          <el-button @click="downloadExcel" :loading="downloading" :disabled="!tableData.length">
            <el-icon><Download /></el-icon> 下载Excel
          </el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 历史曲线图（与实时监控样式一致） -->
    <el-card class="chart-card" v-if="tableData.length">
      <template #header>
        <div class="card-header">
          <span>历史趋势曲线（共 {{ tableData.length }} 条数据）</span>
          <el-select v-model="chartFields" multiple placeholder="选择曲线" size="small" style="width:280px">
            <el-option v-for="f in displayFields" :key="f.key" :label="f.name" :value="f.key" />
          </el-select>
        </div>
      </template>
      <div ref="chartRef" class="chart-container"></div>
    </el-card>

    <!-- 数据表格 -->
    <el-card class="table-card" v-if="tableData.length">
      <template #header>
        <span>数据明细</span>
      </template>
      <el-table :data="pagedData" border size="small" max-height="400" style="width:100%">
        <el-table-column prop="time" label="记录时间" width="200" fixed />
        <el-table-column
          v-for="f in displayFields"
          :key="f.key"
          :prop="f.key"
          :label="f.name"
          :min-width="110"
          align="right"
          :formatter="(row) => formatValue(row[f.key])"
        />
      </el-table>
      <div class="pagination">
        <el-pagination
          v-model:current-page="currentPage"
          v-model:page-size="pageSize"
          :page-sizes="[50, 100, 200, 500]"
          :total="tableData.length"
          layout="total, sizes, prev, pager, next, jumper"
          background
        />
      </div>
    </el-card>

    <el-empty v-if="!loading && !tableData.length" description="请选择时间段查询数据" />
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, onUnmounted, watch, nextTick } from 'vue'
import { ElMessage } from 'element-plus'
import { Search, Download, Calendar, Timer } from '@element-plus/icons-vue'
import * as echarts from 'echarts'
import dayjs from 'dayjs'
import { queryHistory, downloadHistory, getFieldInfo } from '@/api'

const chartRef = ref(null)
let chart = null
const loading = ref(false)
const downloading = ref(false)
const fieldList = ref([])
const tableData = ref([])
const currentPage = ref(1)
const pageSize = ref(100)
const chartFields = ref([])

const queryForm = reactive({
  start: dayjs().subtract(1, 'hour').format('YYYY-MM-DDTHH:mm:ss'),
  end: dayjs().format('YYYY-MM-DDTHH:mm:ss'),
  fields: []
})

// 与实时监控完全一致的颜色池
const CHART_COLORS = [
  '#4fc3f7', '#ff9800', '#4caf50', '#e91e63', '#9c27b0',
  '#00bcd4', '#ff5722', '#8bc34a', '#ffc107', '#03a9f4',
  '#f06292', '#ba68c8', '#795548', '#66bb6a', '#42a5f5',
  '#ffa726', '#ab47bc', '#26c6da', '#ef5350', '#9ccc65'
]
function getColor(idx) { return CHART_COLORS[idx % CHART_COLORS.length] }
function formatValue(val) {
  if (val === undefined || val === null || val === '') return '--'
  if (typeof val === 'number' && !Number.isInteger(val)) return val.toFixed(4)
  return val
}

const displayFields = computed(() => {
  if (queryForm.fields.length === 0) return fieldList.value
  return fieldList.value.filter(f => queryForm.fields.includes(f.key))
})

const pagedData = computed(() => {
  const start = (currentPage.value - 1) * pageSize.value
  return tableData.value.slice(start, start + pageSize.value)
})

async function loadFields() {
  try {
    fieldList.value = await getFieldInfo()
    chartFields.value = fieldList.value.map(f => f.key)
  } catch (e) {
    console.error(e)
  }
}

async function queryData() {
  if (!queryForm.start || !queryForm.end) {
    ElMessage.warning('请选择时间范围')
    return
  }
  try {
    loading.value = true
    const res = await queryHistory(queryForm.start, queryForm.end, queryForm.fields.length ? queryForm.fields : null)
    tableData.value = res.data || []
    currentPage.value = 1
    if (tableData.value.length) {
      ElMessage.success(`查询到 ${res.count} 条数据`)
      nextTick(() => {
        initChart()
        renderChart()
      })
    } else {
      ElMessage.info('该时间段无数据')
    }
  } catch (e) {
    console.error(e)
  } finally {
    loading.value = false
  }
}

function queryToday() {
  queryForm.start = dayjs().startOf('day').format('YYYY-MM-DDTHH:mm:ss')
  queryForm.end = dayjs().format('YYYY-MM-DDTHH:mm:ss')
  queryData()
}

function queryLastHour() {
  queryForm.start = dayjs().subtract(1, 'hour').format('YYYY-MM-DDTHH:mm:ss')
  queryForm.end = dayjs().format('YYYY-MM-DDTHH:mm:ss')
  queryData()
}

function initChart() {
  if (!chart) {
    chart = echarts.init(chartRef.value, 'dark')
    chart.setOption({
      backgroundColor: 'transparent',
      legend: { textStyle: { color: '#8fa3b8' }, top: 5, type: 'scroll' },
      grid: { left: 80, right: 80, top: 50, bottom: 40 },
      tooltip: { trigger: 'axis' }
    })
    window.addEventListener('resize', handleResize)
  }
}

function renderChart() {
  if (!chart || !tableData.value.length) return
  const fields = displayFields.value.filter(f => chartFields.value.includes(f.key))
  const times = tableData.value.map(d => dayjs(d.time).format('HH:mm:ss'))
  // 与实时监控完全一致的多Y轴布局
  const yAxes = fields.map((f, idx) => ({
    type: 'value',
    name: f.name,
    position: idx % 2 === 0 ? 'left' : 'right',
    offset: Math.floor(idx / 2) * 55,
    nameTextStyle: { color: getColor(idx), fontSize: 10 },
    axisLine: { show: true, lineStyle: { color: getColor(idx) } },
    axisLabel: { color: getColor(idx), fontSize: 10 },
    splitLine: { show: idx === 0, lineStyle: { color: 'rgba(255,255,255,0.05)' } },
    scale: true,
    min: function(value) { return value.min - (value.max - value.min) * 0.08; },
    max: function(value) { return value.max + (value.max - value.min) * 0.08; }
  }))
  const series = fields.map((f, idx) => ({
    name: f.name,
    type: 'line',
    yAxisIndex: idx,
    data: tableData.value.map(d => d[f.key]),
    smooth: true,
    symbol: 'none',
    lineStyle: { width: 1.5, color: getColor(idx) },
    emphasis: { focus: 'series' }
  }))
  chart.setOption({
    backgroundColor: 'transparent',
    legend: {
      data: fields.map(f => f.name),
      textStyle: { color: '#8fa3b8' },
      top: 5,
      type: 'scroll'
    },
    grid: { left: 80, right: 80, top: 50, bottom: 60 },
    tooltip: {
      trigger: 'axis',
      backgroundColor: 'rgba(26, 39, 54, 0.95)',
      borderColor: '#2a3a4d',
      textStyle: { color: '#e8eef4' },
      formatter: function(params) {
        let html = `<div style="font-size:12px">${params[0]?.axisValue || ''}</div>`
        params.forEach(p => {
          const rawVal = p.value[1] !== undefined ? p.value[1] : p.value
          const displayVal = (typeof rawVal === 'number' && !Number.isInteger(rawVal)) ? rawVal.toFixed(4) : rawVal
          html += `<div style="display:flex;justify-content:space-between;gap:12px">
            <span style="color:${p.color}">${p.marker}${p.seriesName}</span>
            <span>${displayVal}</span>
          </div>`
        })
        return html
      }
    },
    xAxis: {
      type: 'category',
      data: times,
      axisLine: { lineStyle: { color: '#2a3a4d' } },
      axisLabel: { color: '#8fa3b8', fontSize: 10 },
      splitLine: { show: false }
    },
    yAxis: yAxes,
    series: series,
    dataZoom: [
      {
        type: 'inside',
        xAxisIndex: 0,
        start: 0,
        end: 100,
        zoomOnMouseWheel: true,
        moveOnMouseMove: true,
        moveOnMouseWheel: false
      },
      {
        type: 'slider',
        xAxisIndex: 0,
        start: 0,
        end: 100,
        height: 18,
        bottom: 12,
        borderColor: '#2a3a4d',
        backgroundColor: 'rgba(15, 25, 35, 0.6)',
        fillerColor: 'rgba(79, 195, 247, 0.15)',
        handleStyle: { color: '#4fc3f7', borderColor: '#4fc3f7' },
        moveHandleStyle: { color: '#4fc3f7' },
        textStyle: { color: '#8fa3b8', fontSize: 10 },
        dataBackground: {
          lineStyle: { color: '#2a3a4d' },
          areaStyle: { color: 'rgba(79, 195, 247, 0.05)' }
        },
        selectedDataBackground: {
          lineStyle: { color: '#4fc3f7' },
          areaStyle: { color: 'rgba(79, 195, 247, 0.1)' }
        }
      }
    ]
  }, true)
}

function handleResize() {
  chart && chart.resize()
}

async function downloadExcel() {
  try {
    downloading.value = true
    const blob = await downloadHistory(queryForm.start, queryForm.end, queryForm.fields.length ? queryForm.fields : null)
    const url = window.URL.createObjectURL(new Blob([blob]))
    const link = document.createElement('a')
    link.href = url
    link.download = `plc_data_${dayjs().format('YYYYMMDD_HHmmss')}.xlsx`
    link.click()
    window.URL.revokeObjectURL(url)
    ElMessage.success('下载成功')
  } catch (e) {
    console.error(e)
  } finally {
    downloading.value = false
  }
}

watch(chartFields, () => {
  nextTick(renderChart)
})

onMounted(() => {
  loadFields()
})

onUnmounted(() => {
  window.removeEventListener('resize', handleResize)
  chart && chart.dispose()
})
</script>

<style scoped lang="scss">
.history-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.query-card {
  :deep(.el-form-item) {
    margin-bottom: 0;
  }
}
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.chart-container {
  width: 100%;
  height: 480px;
}
.pagination {
  margin-top: 16px;
  display: flex;
  justify-content: flex-end;
}
</style>
