<template>
  <div class="robot-embed">
    <iframe
      :src="robotSrc"
      class="robot-frame"
      title="生产监控"
      allow="fullscreen; clipboard-read; clipboard-write"
    ></iframe>
  </div>
</template>

<script setup>
defineOptions({ name: 'RobotViewer' })
// 生产监控 / 3D 可视化页面（自包含静态页 public/robot.html，构建后位于站点根 /robot.html）
// 以同源 iframe 嵌入，页面内 WebSocket 与 /api/plc/* 接口自动走当前后端地址
// mode=scene：仿真场景（机械臂 / 工具 / 工件），不叠加采集点云；点云独立到“点云数据”页
// ROBOT_VERSION 随 robot.html 更新而 +1，配合后端 no-cache，避免 iframe 命中旧缓存
const ROBOT_VERSION = '20261126a'
const robotSrc = `/robot.html?mode=scene&v=${ROBOT_VERSION}`
</script>

<style scoped>
.robot-embed {
  /* 抵消 el-main 的 20px 内边距，让画面铺满内容区；顶部 header 高 60px */
  margin: -20px;
  height: calc(100vh - 60px);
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
</style>
