<template>
  <div class="plc-config">
    <!-- 连接配置 -->
    <el-card class="config-card">
      <template #header>
        <div class="card-header">
          <span>PLC 连接配置</span>
          <el-button type="primary" size="small" @click="testConnection" :loading="testing">
            <el-icon><Connection /></el-icon> 测试连接
          </el-button>
        </div>
      </template>
      <el-form :model="connForm" label-width="120px">
        <el-row :gutter="24">
          <el-col :span="7">
            <el-form-item label="配置名称">
              <el-input v-model="connForm.name" />
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="PLC IP地址">
              <el-input v-model="connForm.ip" placeholder="192.168.0.1" />
            </el-form-item>
          </el-col>
          <el-col :span="3">
            <el-form-item label="机架号" label-width="60px">
              <el-input-number v-model="connForm.rack" :min="0" :max="7" :controls="false" style="width: 100%" />
            </el-form-item>
          </el-col>
          <el-col :span="3">
            <el-form-item label="槽号" label-width="50px">
              <el-input-number v-model="connForm.slot" :min="0" :max="31" :controls="false" style="width: 100%" />
            </el-form-item>
          </el-col>
          <el-col :span="3">
            <el-form-item label="间隔(ms)" label-width="70px">
              <el-input-number v-model="connForm.collect_interval_ms" :min="10" :max="1000" :step="10" :controls="false" style="width: 100%" />
            </el-form-item>
          </el-col>
        </el-row>
      </el-form>
    </el-card>

    <!-- 数据点配置 -->
    <el-card class="config-card">
      <template #header>
        <div class="card-header">
          <span>数据点配置（可动态增删）</span>
          <div>
            <el-button size="small" @click="addPoint">
              <el-icon><Plus /></el-icon> 新增数据点
            </el-button>
            <el-button type="primary" size="small" @click="saveAll" :loading="saving" style="margin-left:8px">
              <el-icon><Check /></el-icon> 保存全部
            </el-button>
          </div>
        </div>
      </template>
      <el-table :data="points" border size="small" style="width:100%">
        <el-table-column type="index" label="#" width="50" align="center" />
        <el-table-column label="地址名称" min-width="160">
          <template #default="{ row }">
            <el-input v-model="row.name" size="small" placeholder="如：电源电压" />
          </template>
        </el-table-column>
        <el-table-column label="DB块号" width="110" align="center">
          <template #default="{ row }">
            <el-input-number v-model="row.db_number" :min="1" :max="65535" size="small" controls-position="right" style="width:100%" />
          </template>
        </el-table-column>
        <el-table-column label="字节偏移" width="110" align="center">
          <template #default="{ row }">
            <el-input-number v-model="row.offset" :min="0" :max="65535" :precision="0" size="small" controls-position="right" style="width:100%" />
          </template>
        </el-table-column>
        <el-table-column label="位偏移(0-7)" width="110" align="center">
          <template #default="{ row }">
            <el-input-number
              v-model="row.bit_offset"
              :min="0" :max="7" :precision="0"
              :disabled="row.data_type !== 'BOOL'"
              size="small" controls-position="right"
              style="width:100%"
            />
          </template>
        </el-table-column>
        <el-table-column label="数据类型" width="130" align="center">
          <template #default="{ row }">
            <el-select v-model="row.data_type" size="small" style="width:100%">
              <el-option label="BOOL (1字节)" value="BOOL" />
              <el-option label="BYTE (1字节)" value="BYTE" />
              <el-option label="INT (2字节)" value="INT" />
              <el-option label="REAL (4字节浮点)" value="REAL" />
            </el-select>
          </template>
        </el-table-column>
        <el-table-column label="启用" width="80" align="center">
          <template #default="{ row }">
            <el-switch v-model="row.enabled" :active-value="1" :inactive-value="0" />
          </template>
        </el-table-column>
        <el-table-column label="操作" width="80" align="center" fixed="right">
          <template #default="{ $index }">
            <el-button type="danger" size="small" link @click="removePoint($index)">
              <el-icon><Delete /></el-icon>
            </el-button>
          </template>
        </el-table-column>
      </el-table>
      <div class="tip">
        <el-icon><InfoFilled /></el-icon>
        24小时连续采集模式：所有启用的数据点都会实时采集并按天存入数据库，无需触发信号。
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Connection, Plus, Check, Delete, InfoFilled } from '@element-plus/icons-vue'
import request from '@/api/request'

const testing = ref(false)
const saving = ref(false)
const connForm = reactive({
  name: '默认PLC',
  ip: '192.168.0.1',
  rack: 0,
  slot: 1,
  collect_interval_ms: 50
})
const points = ref([])

async function loadConfig() {
  try {
    const [cfg, pts] = await Promise.all([
      request.get('/plc/config'),
      request.get('/plc/points')
    ])
    Object.assign(connForm, cfg)
    points.value = pts.map(p => ({
      id: p.id,
      name: p.name,
      db_number: p.db_number,
      offset: p.offset,
      bit_offset: p.bit_offset ?? 0,
      data_type: p.data_type,
      is_trigger: 0,
      sort_order: p.sort_order,
      enabled: p.enabled
    }))
  } catch (e) {
    console.error(e)
  }
}

function addPoint() {
  points.value.push({
    id: null,
    name: '新数据点',
    db_number: 1,
    offset: 0,
    bit_offset: 0,
    data_type: 'INT',
    is_trigger: 0,
    sort_order: points.value.length,
    enabled: 1
  })
}

function removePoint(index) {
  ElMessageBox.confirm('确定删除该数据点？', '提示', { type: 'warning' }).then(() => {
    points.value.splice(index, 1)
  }).catch(() => {})
}

async function saveAll() {
  if (!connForm.ip) {
    ElMessage.warning('请填写PLC IP地址')
    return
  }
  if (points.value.length === 0) {
    ElMessage.warning('至少需要一个数据点')
    return
  }
  for (const p of points.value) {
    if (!p.name.trim()) {
      ElMessage.warning('数据点名称不能为空')
      return
    }
  }
  try {
    saving.value = true
    await request.post('/plc/config', connForm)
    await request.post('/plc/points', points.value)
    ElMessage.success('保存成功，采集器已重载')
  } catch (e) {
    console.error(e)
  } finally {
    saving.value = false
  }
}

async function testConnection() {
  try {
    testing.value = true
    const res = await request.post('/plc/test', {
      ip: connForm.ip,
      rack: connForm.rack,
      slot: connForm.slot
    })
    if (res.success) {
      ElMessage.success(res.message)
    } else {
      ElMessage.error(res.message)
    }
  } catch (e) {
    console.error(e)
  } finally {
    testing.value = false
  }
}

onMounted(() => {
  loadConfig()
})
</script>

<style scoped lang="scss">
.plc-config {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.tip {
  margin-top: 12px;
  padding: 10px 14px;
  background: rgba(79, 195, 247, 0.08);
  border-left: 3px solid var(--accent-color);
  border-radius: 4px;
  font-size: 13px;
  color: var(--text-secondary);
  display: flex;
  align-items: center;
  gap: 8px;
}
</style>
