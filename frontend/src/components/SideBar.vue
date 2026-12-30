<template>
  <aside class="sidebar">
    <div class="sidebar-logo">
      <span class="logo-icon">📚</span>
      <span class="logo-text">企业知识库</span>
    </div>

    <div class="nav-menu">
      <div
        class="nav-item"
        :class="{ active: rightView === 'chat' }"
        role="button"
        tabindex="0"
        aria-label="问答"
        @click="goChat"
        @keydown.enter="goChat"
        @keydown.space.prevent="goChat"
      >
        <span class="nav-icon">💬</span>
        <span>问答</span>
      </div>
    </div>

    <div class="split-line"></div>

    <div class="doc-list-title">
      <span>📂 我的文档</span>
      <label class="history-toggle" title="显示历史版本">
        <input type="checkbox" :checked="showHistory" @change="toggleHistory" /> 历史版本
      </label>
    </div>
    <div class="source-filter">
      <select v-model="sourceTypeFilter" aria-label="按来源类型筛选">
        <option value="">全部来源</option>
        <option value="upload">本地上传</option>
        <option value="web">网页</option>
        <option value="ftp">FTP</option>
        <option value="db">数据库</option>
        <option value="api">API</option>
      </select>
    </div>
    <div v-if="appliedSearchKey.trim()" class="search-status">
      <span>搜索：{{ appliedSearchKey.trim() }}</span>
      <button
        class="search-clear"
        aria-label="清除搜索"
        title="清除搜索"
        @click="closeSearch"
      >×</button>
    </div>
    <div class="sidebar-doc-list">
      <div v-if="docLoading" class="doc-state-tip" role="status">加载中…</div>
      <div v-else-if="docError" class="doc-state-tip error">
        <span>{{ docError }}</span>
        <button class="retry-link" @click="loadDocuments">重试</button>
      </div>
      <template v-else>
        <div
          class="doc-item"
          :class="{ active: rightView === 'preview' && currentDoc.id === doc.id }"
          v-for="doc in filterDocList"
          :key="doc.id"
        >
          <div class="doc-row">
            <div
              class="doc-name"
              :title="doc.name"
              role="button"
              tabindex="0"
              :aria-label="`预览文档 ${doc.name}`"
              @click="openPreview(doc)"
              @keydown.enter="openPreview(doc)"
              @keydown.space.prevent="openPreview(doc)"
            >
              <span class="doc-icon">{{ docIcon(doc) }}</span>
              <span class="doc-name-text">{{ doc.name }}</span>
              <span class="source-badge" :title="sourceTypeLabel(doc.source_type)">{{ sourceTypeLabel(doc.source_type) }}</span>
              <span v-if="doc.is_current === false" class="old-badge">旧版 v{{ doc.version }}</span>
            </div>
            <div class="doc-op">
              <span
                class="op-btn preview-icon"
                role="button"
                tabindex="0"
                :aria-label="`预览 ${doc.name}`"
                title="预览"
                @click="openPreview(doc)"
                @keydown.enter="openPreview(doc)"
                @keydown.space.prevent="openPreview(doc)"
              >预览</span>
              <span
                class="op-btn download-icon"
                role="button"
                tabindex="0"
                :aria-label="`下载 ${doc.name}`"
                title="下载"
                @click="handleDownload(doc)"
                @keydown.enter="handleDownload(doc)"
                @keydown.space.prevent="handleDownload(doc)"
              >下载</span>
              <span
                class="op-btn delete-icon"
                role="button"
                tabindex="0"
                :aria-label="`删除 ${doc.name}`"
                title="删除"
                @click="confirmDelete(doc)"
                @keydown.enter="confirmDelete(doc)"
                @keydown.space.prevent="confirmDelete(doc)"
              >删除</span>
            </div>
          </div>
        </div>

        <div v-if="filterDocList.length === 0" class="empty-tip">暂无文档，请先上传</div>
      </template>
    </div>

    <div class="sidebar-bottom">
      <button class="upload-btn" @click="triggerUpload">
        <span class="upload-icon">＋</span>
        <span>上传文件</span>
      </button>
      <div v-if="uploading" class="upload-progress" role="status">
        <div class="upload-progress-bar" :style="{ width: uploadProgress + '%' }"></div>
        <span>上传中 {{ uploadProgress }}%</span>
      </div>
      <input
        ref="fileInput"
        type="file"
        hidden
        multiple
        :accept="UPLOAD_ACCEPT"
        @change="handleFileSelect($event)"
      />
      <span class="tip">{{ UPLOAD_TIP }}</span>
    </div>

    <div class="sidebar-user">
      <span
        class="user-avatar"
        role="button"
        tabindex="0"
        :aria-label="`用户菜单：${user?.username || ''}`"
        title="用户菜单"
        @click="openUserMenu"
        @keydown.enter="openUserMenu"
        @keydown.space.prevent="openUserMenu"
      >{{ user?.username?.slice(0, 1).toUpperCase() || '👤' }}</span>
      <div class="user-meta">
        <div class="user-name">{{ user?.username || '未登录' }}</div>
        <div class="user-dept">{{ user?.department || '—' }}</div>
      </div>
      <span class="user-arrow">▾</span>

      <template v-if="userMenuVisible">
        <div class="dropdown-backdrop" @click="closeUserMenu"></div>
        <div class="user-dropdown" role="menu">
          <template v-if="isAdmin">
            <div class="dropdown-item" role="menuitem" tabindex="0" @click="goAdmin('sources')" @keydown.enter="goAdmin('sources')">🔌 数据源</div>
            <div class="dropdown-item" role="menuitem" tabindex="0" @click="goAdmin('audits')" @keydown.enter="goAdmin('audits')">📋 审计管理</div>
            <div class="dropdown-item" role="menuitem" tabindex="0" @click="goAdmin('graph')" @keydown.enter="goAdmin('graph')">🕸 知识图谱</div>
            <div class="dropdown-item" role="menuitem" tabindex="0" @click="goAdmin('documents')" @keydown.enter="goAdmin('documents')">🛠 管理后台</div>
            <div class="dropdown-sep"></div>
          </template>
          <div class="dropdown-item" role="menuitem" tabindex="0" @click="onUserMenuAction('个人中心')" @keydown.enter="onUserMenuAction('个人中心')">👤 个人中心</div>
          <div class="dropdown-item" role="menuitem" tabindex="0" @click="onUserMenuAction('设置')" @keydown.enter="onUserMenuAction('设置')">⚙️ 设置</div>
          <div class="dropdown-item danger" role="menuitem" tabindex="0" @click="handleLogout" @keydown.enter="handleLogout">🚪 退出登录</div>
        </div>
      </template>
    </div>
  </aside>
</template>

<script setup>
import { useRouter } from 'vue-router'
import { useKnowledge } from '../composables/useKnowledgeBase'
import { useAuth } from '../composables/useAuth'
import {
  UPLOAD_ACCEPT,
  UPLOAD_TIP,
  getFileCategory,
  sourceTypeLabel
} from '../api/knowledge'

const router = useRouter()
const { logout, user, isAdmin } = useAuth()

// 侧边栏用到的状态和文件输入框引用都来自共享仓库
const {
  rightView,
  currentDoc,
  fileInput,
  filterDocList,
  appliedSearchKey,
  sourceTypeFilter,
  closeSearch,
  docLoading,
  docError,
  showHistory,
  toggleHistory,
  loadDocuments,
  goChat,
  openPreview,
  handleDownload,
  confirmDelete,
  triggerUpload,
  handleFileSelect,
  uploading,
  uploadProgress,
  userMenuVisible,
  openUserMenu,
  closeUserMenu,
  onUserMenuAction
} = useKnowledge()

function docIcon(doc) {
  const category = getFileCategory(doc?.name || doc?.source_path)
  if (category === 'image') return '🖼'
  if (category === 'media') return '🎬'
  return '📄'
}

const ADMIN_ROUTES = {
  audits: '/admin/audits',
  graph: '/admin/graph',
  documents: '/admin/documents',
  sources: '/admin/sources'
}

function goAdmin(section) {
  closeUserMenu()
  router.push(ADMIN_ROUTES[section] || '/admin/documents')
}

async function handleLogout() {
  closeUserMenu()
  await logout()
  router.push('/login')
}
</script>

<style scoped>
.sidebar {
  width: 280px;
  flex-shrink: 0;
  background: #ffffff;
  border-right: 1px solid #eef1f6;
  padding: 22px 14px;
  display: flex;
  flex-direction: column;
  height: 100vh;
}
.sidebar-logo {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 10px 20px;
}
.logo-icon {
  font-size: 24px;
}
.logo-text {
  font-size: 17px;
  font-weight: 700;
  background: linear-gradient(135deg, #2563eb, #7c3aed);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
}
.nav-menu {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.nav-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 14px;
  border-radius: 12px;
  color: #334155;
  font-size: 15px;
  cursor: pointer;
  transition: all 0.2s;
}
.nav-item:hover {
  background: #f1f5f9;
}
.nav-item.active {
  background: linear-gradient(135deg, #2563eb, #3b82f6);
  color: #fff;
  font-weight: 600;
  box-shadow: 0 6px 16px rgba(37, 99, 235, 0.25);
}
.nav-icon {
  font-size: 16px;
}
.split-line {
  height: 1px;
  background: #eef1f6;
  margin: 18px 4px;
}
.doc-list-title {
  font-size: 13px;
  color: #64748b;
  padding: 0 8px 10px;
  letter-spacing: 0.5px;
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.history-toggle {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  letter-spacing: 0;
  cursor: pointer;
}
.history-toggle input {
  width: 13px;
  height: 13px;
  margin: 0;
  accent-color: #4f46e5;
  cursor: pointer;
}
.old-badge {
  flex-shrink: 0;
  font-size: 10px;
  line-height: 1;
  padding: 3px 5px;
  border-radius: 5px;
  color: #b45309;
  background: #fef3c7;
}
.search-status {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin: 0 8px 8px;
  padding: 6px 10px;
  border-radius: 8px;
  background: #eff6ff;
  color: #2563eb;
  font-size: 12px;
}
.search-status span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.search-clear {
  border: none;
  background: none;
  color: #2563eb;
  font-size: 16px;
  line-height: 1;
  cursor: pointer;
  padding: 0 2px;
}
.search-clear:hover {
  color: #1d4ed8;
}
.sidebar-doc-list {
  flex: 1;
  overflow-y: auto;
  padding-right: 2px;
}

.doc-item {
  height: 64px;
  min-height: 64px;
  max-height: 64px;
  padding: 0 18px;
  margin-bottom: 12px;
  border-radius: 999px;
  background: #f0f6ff;
  border: 1px solid #dcebff;
  transition: all 0.2s;
  display: flex;
  align-items: center;
}
.doc-item:nth-child(2n) {
  background: #f7f9fc;
  border-color: #edf0f5;
}
.doc-item:hover {
  filter: brightness(1.02);
}
.doc-item.active {
  background: #eef4ff;
  border-color: #bfdbfe;
}

.doc-row {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.doc-name {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 14px;
  cursor: pointer;
  overflow: hidden;
  flex: 1;
  min-width: 0;
}
.doc-icon {
  flex-shrink: 0;
  width: 22px;
  height: 22px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 18px;
}
.doc-name-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.doc-op {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}

.op-btn {
  min-width: 38px;
  height: 26px;
  padding: 0 7px;
  border-radius: 8px;
  background: #ffffff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: all 0.2s;
  border: 1px solid #e8eef5;
  flex-shrink: 0;
  box-sizing: border-box;
  font-size: 11px;
  line-height: 1;
  color: #64748b;
  white-space: nowrap;
}
.op-btn:hover {
  background: #eff6ff;
  border-color: #dbeafe;
  box-shadow: 0 3px 8px rgba(15, 23, 42, 0.07);
}
.preview-icon:hover {
  color: #2563eb;
}
.download-icon:hover {
  color: #0284c7;
}
.delete-icon:hover {
  color: #dc2626;
  background: #fef2f2;
  border-color: #fecaca;
}

.empty-tip {
  font-size: 13px;
  color: #94a3b8;
  padding: 10px 8px;
}
.doc-state-tip {
  font-size: 13px;
  color: #94a3b8;
  padding: 10px 8px;
  display: flex;
  align-items: center;
  gap: 10px;
}
.doc-state-tip.error {
  color: #dc2626;
}
.retry-link {
  border: none;
  background: none;
  color: #2563eb;
  cursor: pointer;
  font-size: 13px;
  padding: 0;
}
.sidebar-user {
  position: relative;
  display: flex;
  align-items: center;
  gap: 11px;
  padding: 10px 12px;
  margin-top: 14px;
  border: 1px solid #e8edf5;
  border-radius: 14px;
  background: #ffffff;
  box-shadow: 0 4px 14px rgba(15, 23, 42, 0.04);
  transition: border-color 0.2s, box-shadow 0.2s;
}
.sidebar-user:hover {
  border-color: #c7d2fe;
  box-shadow: 0 8px 20px rgba(79, 70, 229, 0.1);
}
.user-avatar {
  width: 38px;
  height: 38px;
  flex-shrink: 0;
  border-radius: 50%;
  background: linear-gradient(135deg, #4f46e5, #3b82f6);
  color: #ffffff;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 16px;
  font-weight: 600;
  cursor: pointer;
  box-shadow: 0 4px 12px rgba(79, 70, 229, 0.28);
}
.user-meta {
  min-width: 0;
  flex: 1;
}
.user-name {
  font-size: 14px;
  font-weight: 600;
  color: #0f172a;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.user-dept {
  margin-top: 2px;
  font-size: 12px;
  color: #64748b;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.user-arrow {
  font-size: 12px;
  color: #94a3b8;
}
.user-dropdown {
  position: absolute;
  bottom: calc(100% + 8px);
  left: 0;
  right: 0;
  background: #ffffff;
  border-radius: 14px;
  box-shadow: 0 10px 30px rgba(15, 23, 42, 0.12);
  overflow: hidden;
  z-index: 200;
}
.dropdown-item {
  padding: 11px 16px;
  font-size: 14px;
  cursor: pointer;
  transition: background 0.2s;
}
.dropdown-item:hover {
  background: #f1f5f9;
}
.dropdown-item.danger {
  color: #dc2626;
}
.dropdown-sep {
  height: 1px;
  background: #eef1f6;
  margin: 4px 0;
}
.dropdown-backdrop {
  position: fixed;
  inset: 0;
  z-index: 150;
}

.sidebar-bottom {
  margin-top: 12px;
}
.upload-btn {
  width: 100%;
  height: 44px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  border: none;
  border-radius: 12px;
  background: linear-gradient(90deg, #4f46e5, #3b82f6);
  color: #ffffff;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  box-shadow: 0 8px 18px rgba(79, 70, 229, 0.22);
  transition: transform 0.2s, box-shadow 0.2s;
}
.upload-btn:hover {
  transform: translateY(-1px);
  box-shadow: 0 12px 24px rgba(79, 70, 229, 0.28);
}
.upload-icon {
  font-size: 19px;
  line-height: 1;
}
.upload-progress {
  margin-bottom: 8px;
  padding: 6px 10px;
  border-radius: 10px;
  background: #eff6ff;
  color: #2563eb;
  font-size: 12px;
  text-align: center;
  position: relative;
  overflow: hidden;
}
.upload-progress-bar {
  position: absolute;
  left: 0;
  top: 0;
  bottom: 0;
  background: rgba(37, 99, 235, 0.16);
  transition: width 0.15s;
}
.upload-progress span {
  position: relative;
}
.source-filter {
  margin: 0 8px 8px;
}
.source-filter select {
  width: 100%;
  padding: 6px 10px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  font-size: 12px;
  color: #475569;
  background: #fff;
  outline: none;
  cursor: pointer;
}
.source-filter select:focus {
  border-color: #2563eb;
}
.source-badge {
  flex-shrink: 0;
  font-size: 10px;
  line-height: 1;
  padding: 3px 5px;
  border-radius: 5px;
  color: #1d4ed8;
  background: #eff6ff;
}
.tip {
  display: block;
  text-align: center;
  font-size: 11px;
  color: #94a3b8;
  margin-top: 8px;
  line-height: 1.5;
}

/* ===== 响应式 ===== */
/* 中等屏保持 280px，避免挤掉文档名；仅超窄屏切换为图标模式 */
@media (max-width: 700px) {
  .sidebar {
    width: 64px;
    padding: 16px 8px;
    align-items: center;
  }
  .logo-text,
  .nav-item span:not(.nav-icon),
  .doc-list-title,
  .search-status,
  .source-filter,
  .source-badge,
  .doc-name-text,
  .doc-op,
  .user-meta,
  .user-arrow,
  .tip,
  .upload-btn {
    display: none;
  }
  .sidebar-user {
    padding: 6px;
    justify-content: center;
  }
  .nav-item {
    padding: 12px;
  }
  .sidebar-doc-list {
    width: 100%;
  }
  .doc-item {
    padding: 0;
    justify-content: center;
  }
  .sidebar-bottom {
    width: 100%;
  }
}
</style>
