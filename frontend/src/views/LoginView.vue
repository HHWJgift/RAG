<template>
  <div class="auth-shell">
    <section class="brand-panel">
      <div class="brand-top">
        <span class="brand-mark">K</span>
        <span class="brand-name">企业知识库</span>
      </div>

      <div class="brand-content">
        <div class="brand-eyebrow">ENTERPRISE KNOWLEDGE</div>
        <h2>让知识，随时为你所用</h2>
        <p>汇聚企业文档与团队经验，用自然语言快速找到答案。</p>
        <div class="brand-features">
          <div class="feature-item"><span class="feature-dot"></span>文档集中管理</div>
          <div class="feature-item"><span class="feature-dot"></span>智能问答检索</div>
          <div class="feature-item"><span class="feature-dot"></span>部门权限隔离</div>
        </div>
      </div>

      <div class="brand-footer">安全 · 高效 · 可信赖</div>
    </section>

    <section class="form-panel">
      <div class="login-card">
        <div class="card-heading">
          <div class="mobile-logo">K</div>
          <h1>欢迎回来</h1>
          <p>登录你的账号，继续探索企业知识库</p>
        </div>

        <form class="login-form" @submit.prevent="handleSubmit">
          <label class="input-group">
            <span class="input-label">用户名</span>
            <span class="input-wrap">
              <svg class="input-icon" viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.8'>
                <circle cx='12' cy='8' r='3.4'></circle>
                <path d='M4.5 20a7.5 7.5 0 0 1 15 0'></path>
              </svg>
              <input
                v-model="username"
                type="text"
                autocomplete="username"
                placeholder="请输入用户名"
              />
            </span>
          </label>

          <label class="input-group">
            <span class="input-label">密码</span>
            <span class="input-wrap">
              <svg class="input-icon" viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.8'>
                <rect x='5' y='10' width='14' height='10' rx='2.5'></rect>
                <path d='M8 10V7.5a4 4 0 0 1 8 0V10'></path>
              </svg>
              <input
                v-model="password"
                :type="showPassword ? 'text' : 'password'"
                autocomplete="current-password"
                placeholder="请输入密码"
              />
              <button
                type="button"
                class="eye-btn"
                :aria-label="showPassword ? '隐藏密码' : '显示密码'"
                @click="showPassword = !showPassword"
              >
                <svg v-if="showPassword" viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.8'>
                  <path d='M3 3l18 18'></path>
                  <path d='M10.6 10.7a2 2 0 0 0 2.8 2.8'></path>
                  <path d='M9.5 5.4A9.8 9.8 0 0 1 12 5c5 0 9 4.5 9 7 0 1-.6 2.2-1.7 3.4M6.2 6.2C4.3 7.5 3 9.3 3 12c0 2.5 4 7 9 7 1.4 0 2.7-.3 3.8-.9'></path>
                </svg>
                <svg v-else viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.8'>
                  <path d='M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z'></path>
                  <circle cx='12' cy='12' r='3'></circle>
                </svg>
              </button>
            </span>
          </label>

          <div class="form-meta">
            <label class="remember">
              <input v-model="remember" type="checkbox" />
              <span>记住我</span>
            </label>
            <button type="button" class="link-btn" @click="hint = '请联系管理员重置密码'">
              忘记密码？
            </button>
          </div>

          <p v-if="error" class="error-text">{{ error }}</p>
          <p v-else-if="hint" class="hint-text">{{ hint }}</p>

          <button class="login-btn" type="submit" :disabled="loading">
            <span v-if="loading" class="spinner"></span>
            {{ loading ? '登录中...' : '登录' }}
          </button>
        </form>

        <div class="divider"><span>其他登录方式</span></div>

        <div class="other-login">
          <button
            type="button"
            class="other-btn"
            aria-label="企业微信登录"
            @click="hint = '该登录方式暂未开放'"
          >
            <svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.8'>
              <path d='M8.5 4.5c-3 0-5.5 2.1-5.5 4.8 0 1.5.8 2.8 2 3.7l-.5 2.2 2.3-1.2c.5.1 1.1.2 1.7.2h.7'></path>
              <path d='M21 14.2c0-2.3-2.3-4.2-5.1-4.2s-5.1 1.9-5.1 4.2 2.3 4.2 5.1 4.2c.7 0 1.4-.1 2-.3l2 1-.5-1.9c1-.8 1.6-1.9 1.6-3z'></path>
            </svg>
          </button>
          <button
            type="button"
            class="other-btn"
            aria-label="扫码登录"
            @click="hint = '该登录方式暂未开放'"
          >
            <svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.8'>
              <rect x='4' y='4' width='6' height='6' rx='1'></rect>
              <rect x='14' y='4' width='6' height='6' rx='1'></rect>
              <rect x='4' y='14' width='6' height='6' rx='1'></rect>
              <path d='M14 14h3v3h-3zM20 14v3M17 20h3'></path>
            </svg>
          </button>
        </div>

        <p class="footer-tip">登录即表示你同意 <span class="fake-link">服务条款</span> 与 <span class="fake-link">隐私政策</span></p>
      </div>
    </section>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuth } from '../composables/useAuth'

const router = useRouter()
const route = useRoute()
const { login, loading, error } = useAuth()

const username = ref('')
const password = ref('')
const remember = ref(false)
const showPassword = ref(false)
const hint = ref('')

const REMEMBER_KEY = 'rag-ui-remembered-username'

onMounted(() => {
  try {
    const saved = localStorage.getItem(REMEMBER_KEY)
    if (saved) {
      username.value = saved
      remember.value = true
    }
  } catch {
    // localStorage 不可用时忽略
  }
})

function safeRedirect() {
  const target = route.query.redirect
  return typeof target === 'string' && target.startsWith('/') ? target : '/'
}

async function handleSubmit() {
  hint.value = ''
  if (!username.value.trim() || !password.value) {
    hint.value = '请输入用户名和密码'
    return
  }

  const ok = await login({ username: username.value.trim(), password: password.value })
  if (!ok) return

  try {
    if (remember.value) localStorage.setItem(REMEMBER_KEY, username.value.trim())
    else localStorage.removeItem(REMEMBER_KEY)
  } catch {
    // localStorage 不可用时忽略
  }

  router.push(safeRedirect())
}
</script>

<style scoped>
.auth-shell,
.auth-shell * {
  box-sizing: border-box;
}

.auth-shell {
  min-height: 100vh;
  display: grid;
  grid-template-columns: minmax(0, 1.05fr) minmax(0, 1fr);
  background: #f8fafc;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC",
    "Microsoft YaHei", sans-serif;
}

.brand-panel {
  position: relative;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  padding: 56px 64px;
  color: #ffffff;
  background: linear-gradient(145deg, #1e3a8a 0%, #4f46e5 52%, #7c3aed 100%);
}

.brand-panel::before,
.brand-panel::after {
  content: "";
  position: absolute;
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.08);
}

.brand-panel::before {
  width: 460px;
  height: 460px;
  right: -180px;
  top: -160px;
}

.brand-panel::after {
  width: 320px;
  height: 320px;
  left: -120px;
  bottom: -120px;
}

.brand-top {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  gap: 12px;
}

.brand-mark,
.mobile-logo {
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.16);
  color: #ffffff;
  font-weight: 700;
}

.brand-mark {
  width: 40px;
  height: 40px;
  font-size: 20px;
}

.brand-name {
  font-size: 17px;
  font-weight: 600;
  letter-spacing: 0.5px;
}

.brand-content {
  position: relative;
  z-index: 1;
  max-width: 460px;
}

.brand-eyebrow {
  font-size: 12px;
  letter-spacing: 3px;
  opacity: 0.75;
  margin-bottom: 18px;
}

.brand-content h2 {
  font-size: 42px;
  line-height: 1.25;
  font-weight: 700;
  margin: 0 0 20px;
}

.brand-content p {
  font-size: 16px;
  line-height: 1.8;
  opacity: 0.82;
  margin: 0 0 36px;
}

.brand-features {
  display: flex;
  flex-direction: column;
  gap: 14px;
  font-size: 15px;
}

.feature-item {
  display: flex;
  align-items: center;
  gap: 10px;
  opacity: 0.9;
}

.feature-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #ffffff;
  box-shadow: 0 0 0 5px rgba(255, 255, 255, 0.14);
}

.brand-footer {
  position: relative;
  z-index: 1;
  font-size: 13px;
  letter-spacing: 2px;
  opacity: 0.65;
}

.form-panel {
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 48px 32px;
}

.login-card {
  width: 100%;
  max-width: 420px;
  background: #ffffff;
  border-radius: 20px;
  padding: 40px;
  box-shadow: 0 20px 60px rgba(15, 23, 42, 0.08);
}

.card-heading {
  margin-bottom: 32px;
}

.mobile-logo {
  display: none;
  width: 44px;
  height: 44px;
  font-size: 22px;
  background: linear-gradient(135deg, #4f46e5, #3b82f6);
  margin-bottom: 20px;
}

.card-heading h1 {
  font-size: 30px;
  font-weight: 700;
  color: #0f172a;
  margin: 0 0 10px;
}

.card-heading p {
  font-size: 14px;
  color: #64748b;
  margin: 0;
}

.input-group {
  display: block;
  margin-bottom: 20px;
}

.input-label {
  display: block;
  font-size: 13px;
  font-weight: 600;
  color: #334155;
  margin-bottom: 8px;
}

.input-wrap {
  display: flex;
  align-items: center;
  gap: 10px;
  height: 50px;
  padding: 0 14px;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  background: #ffffff;
  transition: border-color 0.2s, box-shadow 0.2s;
}

.input-wrap:focus-within {
  border-color: #6366f1;
  box-shadow: 0 0 0 3px rgba(99, 102, 241, 0.12);
}

.input-icon {
  width: 18px;
  height: 18px;
  color: #94a3b8;
  flex-shrink: 0;
}

.input-wrap input {
  flex: 1;
  min-width: 0;
  border: none;
  outline: none;
  background: transparent;
  font-size: 14px;
  color: #0f172a;
}

.input-wrap input::placeholder {
  color: #a8b1bf;
}

.eye-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  border: none;
  background: none;
  color: #94a3b8;
  cursor: pointer;
  padding: 4px;
}

.eye-btn:hover {
  color: #4f46e5;
}

.eye-btn svg {
  width: 18px;
  height: 18px;
}

.form-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin: -2px 0 24px;
  font-size: 13px;
}

.remember {
  display: flex;
  align-items: center;
  gap: 8px;
  color: #475569;
  cursor: pointer;
}

.remember input {
  accent-color: #4f46e5;
  width: 15px;
  height: 15px;
}

.link-btn,
.fake-link {
  border: none;
  background: none;
  padding: 0;
  color: #4f46e5;
  font-size: 13px;
  cursor: pointer;
}

.link-btn:hover,
.fake-link:hover {
  text-decoration: underline;
}

.error-text,
.hint-text {
  margin: -12px 0 18px;
  font-size: 13px;
}

.error-text {
  color: #dc2626;
}

.hint-text {
  color: #64748b;
}

.login-btn {
  width: 100%;
  height: 48px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  border: none;
  border-radius: 12px;
  background: linear-gradient(90deg, #4f46e5, #3b82f6);
  color: #ffffff;
  font-size: 15px;
  font-weight: 600;
  cursor: pointer;
  box-shadow: 0 12px 24px rgba(79, 70, 229, 0.25);
  transition: transform 0.2s, box-shadow 0.2s;
}

.login-btn:hover:not(:disabled) {
  transform: translateY(-1px);
  box-shadow: 0 16px 30px rgba(79, 70, 229, 0.3);
}

.login-btn:disabled {
  opacity: 0.7;
  cursor: not-allowed;
}

.spinner {
  width: 15px;
  height: 15px;
  border: 2px solid rgba(255, 255, 255, 0.45);
  border-top-color: #ffffff;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

.divider {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 28px 0 20px;
  color: #94a3b8;
  font-size: 12px;
}

.divider::before,
.divider::after {
  content: "";
  flex: 1;
  height: 1px;
  background: #e2e8f0;
}

.other-login {
  display: flex;
  justify-content: center;
  gap: 16px;
}

.other-btn {
  width: 42px;
  height: 42px;
  display: flex;
  align-items: center;
  justify-content: center;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  background: #ffffff;
  color: #64748b;
  cursor: pointer;
  transition: color 0.2s, border-color 0.2s, background 0.2s;
}

.other-btn:hover {
  color: #4f46e5;
  border-color: #c7d2fe;
  background: #eef2ff;
}

.other-btn svg {
  width: 20px;
  height: 20px;
}

.footer-tip {
  margin: 26px 0 0;
  text-align: center;
  font-size: 12px;
  color: #94a3b8;
}

@media (max-width: 960px) {
  .auth-shell {
    grid-template-columns: 1fr;
  }

  .brand-panel {
    display: none;
  }

  .mobile-logo {
    display: flex;
  }
}

@media (max-width: 480px) {
  .form-panel {
    padding: 24px 16px;
  }

  .login-card {
    padding: 32px 22px;
    border-radius: 16px;
  }

  .card-heading h1 {
    font-size: 26px;
  }
}
</style>
