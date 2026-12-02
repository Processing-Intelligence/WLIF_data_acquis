import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { login as apiLogin, getCurrentUser } from '@/api'

export const useUserStore = defineStore('user', () => {
  // 已取消登录密码验证，默认以 admin 身份进入
  const token = ref(localStorage.getItem('token') || 'guest-no-auth')
  const username = ref(localStorage.getItem('username') || 'admin')
  const fullName = ref(localStorage.getItem('fullName') || '管理员')
  const role = ref(localStorage.getItem('role') || 'admin')

  const isAdmin = computed(() => role.value === 'admin')
  const isOperator = computed(() => ['admin', 'operator'].includes(role.value))

  async function login(usernameVal, password) {
    const res = await apiLogin(usernameVal, password)
    token.value = res.access_token
    username.value = res.username
    fullName.value = res.full_name
    role.value = res.role
    localStorage.setItem('token', res.access_token)
    localStorage.setItem('username', res.username)
    localStorage.setItem('fullName', res.full_name)
    localStorage.setItem('role', res.role)
    return res
  }

  async function fetchUserInfo() {
    try {
      const res = await getCurrentUser()
      username.value = res.username
      fullName.value = res.full_name
      role.value = res.role
      localStorage.setItem('username', res.username)
      localStorage.setItem('fullName', res.full_name)
      localStorage.setItem('role', res.role)
    } catch (e) {
      // 已取消登录验证，获取用户信息失败时保持默认 admin 身份
    }
  }

  function logout() {
    // 已取消登录验证，logout 仅重置为默认 admin 身份，不跳登录页
    token.value = 'guest-no-auth'
    username.value = 'admin'
    fullName.value = '管理员'
    role.value = 'admin'
    localStorage.setItem('token', 'guest-no-auth')
    localStorage.setItem('username', 'admin')
    localStorage.setItem('fullName', '管理员')
    localStorage.setItem('role', 'admin')
  }

  return { token, username, fullName, role, isAdmin, isOperator, login, fetchUserInfo, logout }
})
