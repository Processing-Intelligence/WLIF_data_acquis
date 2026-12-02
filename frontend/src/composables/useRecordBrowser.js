/**
 * 检测记录浏览器通用逻辑
 *
 * - 首屏 GET /api/records/{category} 加载磁盘全部历史记录；
 * - 经 /ws/realtime 订阅 record_event，按 record.id 去重增量入库，无需轮询；
 * - 默认锁定最新一条（stickToTail），手动翻页后解除锁定，可一键回到最新；
 * - 统一提供左右箭头与键盘 ←/→ 回放。
 */
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { WsClient } from '@/utils/ws'
import { listRecords } from '@/api'

export function useRecordBrowser(category) {
  const records = ref([])
  const currentIndex = ref(-1)
  const loading = ref(false)
  const wsConnected = ref(false)
  const stickToTail = ref(true)

  let ws = null

  const currentRecord = computed(() =>
    currentIndex.value >= 0 ? records.value[currentIndex.value] : null)
  const atHead = computed(() => currentIndex.value <= 0)
  const atTail = computed(() => currentIndex.value >= records.value.length - 1)

  async function refresh() {
    loading.value = true
    try {
      const res = await listRecords(category)
      records.value = Array.isArray(res.records) ? res.records : []
      if (records.value.length) {
        currentIndex.value = stickToTail.value ? records.value.length - 1 : Math.min(currentIndex.value, records.value.length - 1)
      } else {
        currentIndex.value = -1
      }
    } finally {
      loading.value = false
    }
  }

  // WS 增量：同 id 覆盖，新 id 按时间戳字典序插入
  function upsert(record) {
    if (!record || record.category !== category) return
    const idx = records.value.findIndex((r) => r.id === record.id)
    if (idx >= 0) {
      records.value[idx] = record
      return
    }
    let insertAt = records.value.findIndex((r) => r.id > record.id)
    if (insertAt < 0) insertAt = records.value.length
    records.value.splice(insertAt, 0, record)
    if (insertAt <= currentIndex.value) currentIndex.value += 1
    if (stickToTail.value) currentIndex.value = records.value.length - 1
  }

  function prev() {
    if (currentIndex.value > 0) {
      currentIndex.value -= 1
      stickToTail.value = false
    }
  }

  function next() {
    if (currentIndex.value < records.value.length - 1) {
      currentIndex.value += 1
      if (currentIndex.value === records.value.length - 1) stickToTail.value = true
    }
  }

  function jumpLatest() {
    if (records.value.length) {
      currentIndex.value = records.value.length - 1
      stickToTail.value = true
    }
  }

  function onKeydown(e) {
    if (e.key === 'ArrowLeft') prev()
    else if (e.key === 'ArrowRight') next()
  }

  function handleWsMessage(msg) {
    if (msg._msgType === 'record_event') {
      upsert(msg.record)
    }
  }

  onMounted(async () => {
    await refresh()
    window.addEventListener('keydown', onKeydown)
    const wsUrl = (import.meta.env.VITE_WS_BASE || '/ws') + '/realtime'
    ws = new WsClient(
      wsUrl,
      handleWsMessage,
      () => { wsConnected.value = true },
      () => { wsConnected.value = false }
    )
    ws.connect()
  })

  onUnmounted(() => {
    window.removeEventListener('keydown', onKeydown)
    if (ws) ws.close()
  })

  return {
    records,
    currentIndex,
    currentRecord,
    loading,
    wsConnected,
    stickToTail,
    atHead,
    atTail,
    refresh,
    prev,
    next,
    jumpLatest
  }
}
