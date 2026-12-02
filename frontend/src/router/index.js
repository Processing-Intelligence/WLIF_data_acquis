import { createRouter, createWebHistory } from 'vue-router'
import { useUserStore } from '@/store'

const routes = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/views/Login.vue'),
    meta: { title: '登录' }
  },
  {
    path: '/',
    component: () => import('@/views/Layout.vue'),
    redirect: '/dashboard',
    children: [
      {
        path: 'dashboard',
        name: 'Dashboard',
        component: () => import('@/views/Dashboard.vue'),
        meta: { title: '数据监控', icon: 'Odometer' }
      },
      {
        path: 'robot-viewer',
        name: 'RobotViewer',
        component: () => import('@/views/RobotViewer.vue'),
        meta: { title: '生产监控', icon: 'Box' }
      },
      {
        path: 'vision-2d',
        name: 'Vision2D',
        component: () => import('@/views/Vision2D.vue'),
        meta: { title: '2D视觉', icon: 'Camera' }
      },
      {
        path: 'profile-25d',
        name: 'Profile25D',
        component: () => import('@/views/Profile25D.vue'),
        meta: { title: '2.5D轮廓', icon: 'TrendCharts' }
      },
      {
        path: 'pointcloud-data',
        name: 'PointCloudViewer',
        component: () => import('@/views/PointCloudViewer.vue'),
        meta: { title: '点云数据', icon: 'MapLocation' }
      },
      {
        path: 'history',
        name: 'History',
        component: () => import('@/views/History.vue'),
        meta: { title: '历史数据', icon: 'DataLine' }
      },
      {
        path: 'plc-config',
        name: 'PlcConfig',
        component: () => import('@/views/PlcConfig.vue'),
        meta: { title: 'PLC配置', icon: 'Setting', roles: ['admin', 'operator'] }
      },
      {
        path: 'force-monitor',
        name: 'ForceMonitor',
        component: () => import('@/views/ForceMonitor.vue'),
        meta: { title: '监控强制', icon: 'Monitor', roles: ['admin', 'operator'] }
      },
      {
        path: 'users',
        name: 'UserManage',
        component: () => import('@/views/UserManage.vue'),
        meta: { title: '用户管理', icon: 'User', roles: ['admin'] }
      }
    ]
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

router.beforeEach((to, from, next) => {
  const userStore = useUserStore()
  document.title = to.meta.title ? `${to.meta.title} - 追知工科智采平台` : '追知工科智采平台'
  // 已取消登录密码验证，所有路由直接放行
  next()
})

export default router
