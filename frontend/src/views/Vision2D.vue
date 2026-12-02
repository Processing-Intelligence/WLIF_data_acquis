<template>
  <div class="vision-page">
    <!-- 顶部工具条 -->
    <div class="page-header">
      <div class="header-left">
        <span class="page-title">2D视觉</span>
        <span class="ws-dot" :class="{ online: wsConnected }" :title="wsConnected ? '实时推送已连接' : '实时推送未连接'"></span>
      </div>
      <div class="record-meta">
        <span class="meta-item">检测记录：<b>{{ records.length ? currentIndex + 1 : '-' }} / {{ records.length || '-' }}</b></span>
        <span class="meta-item" v-if="currentRecord">程序号：<b>{{ currentRecord.program_num || '-' }}</b></span>
        <span class="meta-item">拍摄时间：<b>{{ currentRecord ? formatTime(currentRecord.id) : '-' }}</b></span>
        <el-button v-if="!stickToTail" size="small" type="primary" plain @click="jumpLatest">回到最新</el-button>
      </div>
    </div>

    <!-- 双画面回放区 -->
    <div class="viewer-body" tabindex="0">
      <el-button
        class="nav-arrow nav-arrow-left"
        circle
        :disabled="atHead"
        @click="prev"
      >
        <el-icon><ArrowLeft /></el-icon>
      </el-button>

      <div class="vision-panel">
        <div class="panel-title">检测前（粗定位纠偏前）</div>
        <div class="panel-canvas">
          <img v-if="beforeUrl" :src="beforeUrl" class="panel-img" alt="检测前" />
          <div v-else class="panel-empty">
            <el-icon class="empty-icon"><Picture /></el-icon>
            <span class="empty-text">{{ records.length ? '本组无检测前画面' : '暂无检测记录' }}</span>
          </div>
        </div>
      </div>

      <div class="panel-divider"></div>

      <div class="vision-panel">
        <div class="panel-title">检测后（粗定位纠偏后）</div>
        <div class="panel-canvas">
          <img v-if="afterUrl" :src="afterUrl" class="panel-img" alt="检测后" />
          <div v-else class="panel-empty">
            <el-icon class="empty-icon"><Picture /></el-icon>
            <span class="empty-text">{{ records.length ? '本组无检测后画面' : '暂无检测记录' }}</span>
          </div>
        </div>
      </div>

      <el-button
        class="nav-arrow nav-arrow-right"
        circle
        :disabled="atTail"
        @click="next"
      >
        <el-icon><ArrowRight /></el-icon>
      </el-button>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { ArrowLeft, ArrowRight, Picture } from '@element-plus/icons-vue'
import { useRecordBrowser } from '@/composables/useRecordBrowser'
import { recordFileUrl } from '@/api'

defineOptions({ name: 'Vision2D' })

const {
  records, currentIndex, currentRecord, wsConnected, stickToTail,
  atHead, atTail, prev, next, jumpLatest
} = useRecordBrowser('vision2d')

// 后端记录槽位 -> 可访问的白名单文件 URL
const beforeUrl = computed(() =>
  currentRecord.value && currentRecord.value.before_rel
    ? recordFileUrl('vision2d', currentRecord.value.before_rel) : '')
const afterUrl = computed(() =>
  currentRecord.value && currentRecord.value.after_rel
    ? recordFileUrl('vision2d', currentRecord.value.after_rel) : '')

// 记录 id 即归档时间戳（%Y-%m-%d-%H_%M_%S），转成易读形式
function formatTime(id) {
  return String(id).replace(/-(\d{2})_(\d{2})_(\d{2})$/, ' $1:$2:$3')
}
</script>

<style scoped>
.vision-page {
  /* 抵消 el-main 的 20px 内边距，铺满内容区；顶部 header 高 60px */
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
  outline: none;
  min-height: 0;
}
.vision-panel {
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
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}
.panel-img {
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
}
.panel-divider {
  width: 2px;
  background: #1e293b;
  flex: none;
}
.panel-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  color: #64748b;
}
.empty-icon {
  font-size: 56px;
  color: #5b6b82;
}
.empty-text {
  font-size: 14px;
  color: #7c8da3;
}
/* 悬浮回放箭头 */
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
