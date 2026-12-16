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

    <div class="doc-list-title">📂 我的文档</div>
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
              <span class="doc-icon">📄</span>
              <span class="doc-name-text">{{ doc.name }}</span>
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
        <span>＋</span> 上传文件
      </button>
      <input
        ref="fileInput"
        type="file"
        hidden
        multiple
        accept=".pdf,.txt,.md,.docx,.pptx"
        @change="handleFileSelect($event)"
      />
      <span class="tip">PDF / TXT / MD / DOCX / PPTX，单文件 ≤50MB</span>
    </div>
  </aside>
</template>

<script setup>
import { useKnowledge } from '../composables/useKnowledgeBase'

// 侧边栏用到的状态和文件输入框引用都来自共享仓库
const {
  rightView,
  currentDoc,
  fileInput,
  filterDocList,
  docLoading,
  docError,
  loadDocuments,
  goChat,
  openPreview,
  handleDownload,
  confirmDelete,
  triggerUpload,
  handleFileSelect
} = useKnowledge()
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
.sidebar-bottom {
  margin-top: 12px;
  padding-top: 14px;
  border-top: 1px solid #eef1f6;
}
.upload-btn {
  width: 100%;
  background: #fff;
  color: #2563eb;
  border: 1.5px dashed #93c5fd;
  padding: 10px;
  border-radius: 12px;
  cursor: pointer;
  font-size: 14px;
  transition: all 0.2s;
}
.upload-btn:hover {
  background: #eff6ff;
  border-color: #2563eb;
}
.tip {
  display: block;
  text-align: center;
  font-size: 12px;
  color: #94a3b8;
  margin-top: 6px;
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
  .doc-name-text,
  .doc-op,
  .tip,
  .upload-btn {
    display: none;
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
