<template>
  <el-container class="layout-container">
    <!-- 侧边栏 -->
    <el-aside width="220px" class="sidebar">
      <div class="sidebar-header">
        <img src="/logo.jpg" class="logo-icon" alt="logo" />
        <span class="logo-text">追知工科</span>
      </div>
      <el-menu
        :default-active="activeMenu"
        class="sidebar-menu"
        background-color="transparent"
        text-color="#8fa3b8"
        active-text-color="#4fc3f7"
        router
      >
        <el-menu-item v-for="item in menuItems" :key="item.path" :index="item.path">
          <el-icon><component :is="item.icon" /></el-icon>
          <span>{{ item.title }}</span>
        </el-menu-item>
      </el-menu>
    </el-aside>

    <!-- 主内容区 -->
    <el-container>
      <el-header class="header">
        <div class="header-left">
          <span class="page-title">{{ currentTitle }}</span>
        </div>
        <div class="header-right">
          <el-tag :type="plcConnected ? 'success' : 'danger'" size="small" class="conn-tag">
            <span class="status-dot" :class="{ active: plcConnected }"></span>
            PLC {{ plcConnected ? '已连接' : '未连接' }}
          </el-tag>
          <el-dropdown @command="handleCommand">
            <span class="user-info">
              <el-avatar :size="32" class="user-avatar">{{ userStore.fullName.charAt(0) || 'U' }}</el-avatar>
              <span class="user-name">{{ userStore.fullName || userStore.username }}</span>
              <el-tag size="small" class="role-tag">{{ roleText }}</el-tag>
              <el-icon><ArrowDown /></el-icon>
            </span>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="password">修改密码</el-dropdown-item>
                <el-dropdown-item command="logout" divided>退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </el-header>
      <el-main class="main-content" :class="{ 'is-fullscreen-page': isFullscreenRoute }">
        <router-view v-slot="{ Component }">
          <keep-alive :include="['RobotViewer', 'PointCloudViewer']">
            <component :is="Component" />
          </keep-alive>
        </router-view>
      </el-main>
    </el-container>

    <!-- 修改密码对话框 -->
    <el-dialog v-model="pwdDialogVisible" title="修改密码" width="400px">
      <el-form ref="pwdFormRef" :model="pwdForm" :rules="pwdRules" label-width="80px">
        <el-form-item label="原密码" prop="oldPassword">
          <el-input v-model="pwdForm.oldPassword" type="password" show-password />
        </el-form-item>
        <el-form-item label="新密码" prop="newPassword">
          <el-input v-model="pwdForm.newPassword" type="password" show-password />
        </el-form-item>
        <el-form-item label="确认密码" prop="confirmPassword">
          <el-input v-model="pwdForm.confirmPassword" type="password" show-password />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="pwdDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="handleChangePassword">确认</el-button>
      </template>
    </el-dialog>
  </el-container>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowDown } from '@element-plus/icons-vue'
import { useUserStore } from '@/store'
import { changePassword, getHealth } from '@/api'

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()

const plcConnected = ref(false)
const pwdDialogVisible = ref(false)
const pwdFormRef = ref(null)
const pwdForm = ref({ oldPassword: '', newPassword: '', confirmPassword: '' })

const menuItems = computed(() => {
  const all = [
    { path: '/robot-viewer', title: '生产监控', icon: 'Box' },
    { path: '/dashboard', title: '数据监控', icon: 'Odometer' },
    { path: '/vision-2d', title: '2D视觉', icon: 'Camera' },
    { path: '/profile-25d', title: '2.5D轮廓', icon: 'TrendCharts' },
    { path: '/pointcloud-data', title: '点云数据', icon: 'MapLocation' },
    { path: '/history', title: '历史数据', icon: 'DataLine' },
    { path: '/plc-config', title: 'PLC配置', icon: 'Setting', roles: ['admin', 'operator'] },
    { path: '/force-monitor', title: '监控强制', icon: 'Monitor', roles: ['admin', 'operator'] },
    { path: '/users', title: '用户管理', icon: 'User', roles: ['admin'] }
  ]
  return all.filter(item => !item.roles || item.roles.includes(userStore.role))
})

const activeMenu = computed(() => route.path)
const currentTitle = computed(() => route.meta.title || '')
// 全屏画布类页面：主区禁止滚动，避免系统显示缩放（125%/150%）下亚像素溢出产生滚动条或缝隙
const fullscreenRoutes = ['/robot-viewer', '/vision-2d', '/profile-25d', '/pointcloud-data']
const isFullscreenRoute = computed(() => fullscreenRoutes.includes(route.path))

const roleText = computed(() => {
  const map = { admin: '管理员', operator: '操作员', viewer: '查看者' }
  return map[userStore.role] || userStore.role
})

const pwdRules = {
  oldPassword: [{ required: true, message: '请输入原密码', trigger: 'blur' }],
  newPassword: [
    { required: true, message: '请输入新密码', trigger: 'blur' },
    { min: 6, message: '密码至少6位', trigger: 'blur' }
  ],
  confirmPassword: [
    { required: true, message: '请确认新密码', trigger: 'blur' },
    {
      validator: (rule, value, callback) => {
        if (value !== pwdForm.value.newPassword) callback(new Error('两次密码不一致'))
        else callback()
      },
      trigger: 'blur'
    }
  ]
}

let healthTimer = null

async function checkHealth() {
  try {
    const res = await getHealth()
    plcConnected.value = res.plc_connected
  } catch (e) {
    plcConnected.value = false
  }
}

function handleCommand(cmd) {
  if (cmd === 'logout') {
    ElMessageBox.confirm('确定要退出登录吗？', '提示', { type: 'warning' }).then(() => {
      userStore.logout()
      // 已取消登录验证，退出后刷新当前页即可，不跳登录页
      location.reload()
    }).catch(() => {})
  } else if (cmd === 'password') {
    pwdForm.value = { oldPassword: '', newPassword: '', confirmPassword: '' }
    pwdDialogVisible.value = true
  }
}

async function handleChangePassword() {
  try {
    await pwdFormRef.value.validate()
    await changePassword(pwdForm.value.oldPassword, pwdForm.value.newPassword)
    ElMessage.success('密码修改成功')
    pwdDialogVisible.value = false
    // 已取消登录验证，修改密码后不跳登录页
  } catch (e) {
    if (e !== false) console.error(e)
  }
}

onMounted(() => {
  checkHealth()
  healthTimer = setInterval(checkHealth, 5000)
})

onUnmounted(() => {
  if (healthTimer) clearInterval(healthTimer)
})
</script>

<style scoped lang="scss">
.layout-container {
  height: 100vh;
}

.sidebar {
  background: #0f1923;
  border-right: 1px solid #1e2d3d;
  display: flex;
  flex-direction: column;
}

.sidebar-header {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 20px;
  border-bottom: 1px solid #1e2d3d;
}
.logo-icon {
  width: 36px;
  height: 36px;
  object-fit: contain;
  border-radius: 8px;
  background: #fff;
  padding: 2px;
}
.logo-text {
  font-size: 18px;
  font-weight: 600;
  color: #e8eef4;
}

.sidebar-menu {
  flex: 1;
  border-right: none !important;
  padding-top: 12px;
}
.sidebar-menu .el-menu-item {
  height: 48px;
  margin: 4px 12px;
  border-radius: 8px;
  &.is-active {
    background: rgba(79, 195, 247, 0.1) !important;
  }
  &:hover {
    background: rgba(79, 195, 247, 0.05) !important;
  }
}

.header {
  background: #131f2c;
  border-bottom: 1px solid #1e2d3d;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 24px;
  height: 60px !important;
}
.page-title {
  font-size: 18px;
  font-weight: 600;
  color: #e8eef4;
}
.header-right {
  display: flex;
  align-items: center;
  gap: 20px;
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
.user-info {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  color: #e8eef4;
}
.user-avatar {
  background: linear-gradient(135deg, #1e3a5f, #2c5282);
  color: #4fc3f7;
}
.user-name {
  font-size: 14px;
}
.role-tag {
  background: rgba(79, 195, 247, 0.15);
  color: #4fc3f7;
  border: none;
}

.main-content {
  background: #0f1923;
  padding: 20px;
  overflow-y: auto;
}
.main-content.is-fullscreen-page {
  overflow: hidden;
}
</style>
