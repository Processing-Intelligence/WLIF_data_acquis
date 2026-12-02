<template>
  <div class="robot-embed">
    <iframe
      ref="frameRef"
      :src="cloudSrc"
      class="robot-frame"
      title="点云数据"
      allow="fullscreen; clipboard-read; clipboard-write"
      @load="onFrameLoad"
    ></iframe>

    <!-- 顶部悬浮记录条：列表/箭头回放由外层 Vue 管理，robot.html 只负责渲染当前点云 -->
    <div class="record-bar">
      <span class="bar-title">点云记录</span>
      <span class="ws-dot" :class="{ online: wsConnected }" :title="wsConnected ? '实时推送已连接' : '实时推送未连接'"></span>
      <el-button class="bar-btn" circle size="small" :disabled="atHead" @click="prev">
        <el-icon><ArrowLeft /></el-icon>
      </el-button>
      <span class="bar-count">{{ records.length ? currentIndex + 1 : '-' }} / {{ records.length || '-' }}</span>
      <el-button class="bar-btn" circle size="small" :disabled="atTail" @click="next">
        <el-icon><ArrowRight /></el-icon>
      </el-button>
      <span class="bar-meta" v-if="currentRecord">
        程序号 {{ currentRecord.program_num || '-' }} ｜ {{ currentRecord.id }}
      </span>
      <span class="bar-meta muted" v-else>暂无点云记录</span>
      <el-button v-if="!stickToTail" size="small" type="primary" plain @click="jumpLatest">回到最新</el-button>
      <span v-if="loadHint" class="bar-hint" :class="{ error: loadError }">{{ loadHint }}</span>
    </div>
  </div>
</template>

<script setup>
import { ref, watch, onMounted, onUnmounted } from 'vue'
import { ArrowLeft, ArrowRight } from '@element-plus/icons-vue'
import { useRecordBrowser } from '@/composables/useRecordBrowser'
import { recordFileUrl } from '@/api'

defineOptions({ name: 'PointCloudViewer' })

// 点云数据页：仅展示采集 CSV 点云/激光点，不加载机械臂、工具、工件等虚拟场景对象
// 复用自包含静态页 public/robot.html，经 ?mode=pointcloud 进入点云模式
const ROBOT_VERSION = '20261202a'
const cloudSrc = `/robot.html?mode=pointcloud&v=${ROBOT_VERSION}`

const {
  records, currentIndex, currentRecord, wsConnected, stickToTail,
  atHead, atTail, prev, next, jumpLatest
} = useRecordBrowser('pointcloud')

const frameRef = ref(null)
const frameReady = ref(false)
const loadHint = ref('')
const loadError = ref(false)
let retryTimer = null
let hintTimer = null
let currentLabel = ''

function onFrameLoad() {
  frameReady.value = true
  pushCurrentRecord()
}

function clearRetry() {
  if (retryTimer) {
    clearInterval(retryTimer)
    retryTimer = null
  }
}

function flashHint(text, isError = false) {
  loadHint.value = text
  loadError.value = isError
  if (hintTimer) clearTimeout(hintTimer)
  hintTimer = setTimeout(() => { loadHint.value = '' }, 3000)
}

// 向 robot.html 下发当前记录的 x/z CSV 地址；iframe 初始化有时序，带重试直到回执
function pushCurrentRecord() {
  clearRetry()
  const record = currentRecord.value
  if (!frameReady.value || !record) return
  if (!record.before_rel || !record.after_rel) {
    flashHint('该记录缺少轮廓文件', true)
    return
  }
  const payload = {
    type: 'zhuizhi-load-cloud',
    xUrl: recordFileUrl('pointcloud', record.before_rel),
    zUrl: recordFileUrl('pointcloud', record.after_rel),
    label: record.id
  }
  currentLabel = record.id
  const win = frameRef.value && frameRef.value.contentWindow
  if (!win) return
  const send = () => {
    try { win.postMessage(payload, window.location.origin) } catch (e) { /* iframe 未就绪，等待重试 */ }
  }
  send()
  retryTimer = setInterval(send, 600)
}

function onFrameMessage(event) {
  const msg = event.data
  if (!msg || msg.type !== 'zhuizhi-cloud-loaded') return
  if (msg.label !== currentLabel) return
  clearRetry()
  if (msg.ok) {
    flashHint('点云已加载：' + msg.label)
  } else {
    flashHint('点云加载失败：' + (msg.error || '未知错误'), true)
  }
}

watch(currentRecord, () => { pushCurrentRecord() })

onMounted(() => {
  window.addEventListener('message', onFrameMessage)
})

onUnmounted(() => {
  window.removeEventListener('message', onFrameMessage)
  clearRetry()
  if (hintTimer) clearTimeout(hintTimer)
})
</script>

<style scoped>
.robot-embed {
  /* 抵消 el-main 的 20px 内边距，让画面铺满内容区；顶部 header 高 60px */
  margin: -20px;
  height: calc(100vh - 60px);
  position: relative;
  background: #0d1117;
  overflow: hidden;
}
.robot-frame {
  width: 100%;
  height: 100%;
  border: 0;
  display: block;
  background: #0d1117;
}
.record-bar {
  position: absolute;
  top: 12px;
  left: 50%;
  transform: translateX(-50%);
  z-index: 10;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 16px;
  background: rgba(17, 28, 46, 0.88);
  border: 1px solid #334155;
  border-radius: 10px;
  color: #e2e8f0;
  font-size: 13px;
  backdrop-filter: blur(6px);
  box-shadow: 0 6px 20px rgba(0, 0, 0, 0.35);
  max-width: calc(100% - 40px);
}
.bar-title {
  font-weight: 600;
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
.bar-btn {
  flex: none;
}
.bar-count {
  min-width: 64px;
  text-align: center;
  font-variant-numeric: tabular-nums;
  color: #cbd5e1;
}
.bar-meta {
  color: #94a3b8;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 360px;
}
.bar-meta.muted {
  color: #64748b;
}
.bar-hint {
  color: #38bdf8;
  white-space: nowrap;
}
.bar-hint.error {
  color: #f87171;
}
</style>
