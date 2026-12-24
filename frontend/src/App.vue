<template>
  <div class="root-app">
    <!-- ============ 左侧侧边栏 ============ -->
    <SideBar />

    <!-- ============ 右侧大块 ============ -->
    <main class="main-container">
      <ChatPanel v-if="rightView === 'chat'" />
      <DocPreview v-else />
    </main>

    <!-- ============ 弹窗 ============ -->
    <DeleteModal />
    <SearchModal />
    <CitationModal />
    <ToolPanel />

    <!-- 轻量提示（替代 alert） -->
    <transition name="toast">
      <div v-if="toastText" class="toast">{{ toastText }}</div>
    </transition>
  </div>
</template>

<script setup>
import { provide } from 'vue'
import { createKnowledgeBase, knowledgeKey } from './composables/useKnowledgeBase'
import SideBar from './components/SideBar.vue'
import ChatPanel from './components/ChatPanel.vue'
import DocPreview from './components/DocPreview.vue'
import DeleteModal from './components/DeleteModal.vue'
import SearchModal from './components/SearchModal.vue'
import CitationModal from './components/CitationModal.vue'
import ToolPanel from './components/ToolPanel.vue'

// 整个应用创建一次状态仓库，向下注入，所有组件共享同一份状态
const kb = createKnowledgeBase()
provide(knowledgeKey, kb)

const { rightView, toastText } = kb
</script>

<style>
* {
  box-sizing: border-box;
  margin: 0;
  padding: 0;
}
html,
body,
#app {
  width: 100%;
  height: 100%;
  overflow: hidden;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC",
    "Microsoft YaHei", sans-serif;
}
.root-app {
  display: flex;
  width: 100%;
  height: 100vh;
}
.main-container {
  flex: 1;
  min-width: 0;
  height: 100vh;
  overflow: hidden;
  background: #f7f8fb;
}

/* Markdown 渲染内容（v-html 不带 scoped 标记，放全局） */
.bubble-text p {
  margin: 0 0 6px;
}
.bubble-text p:last-child {
  margin-bottom: 0;
}
.bubble-text ul {
  margin: 4px 0;
  padding-left: 20px;
  list-style: disc;
}
.bubble-text li {
  margin: 2px 0;
}
.bubble-text strong {
  font-weight: 700;
}
.cite {
  color: #2563eb;
  font-size: 11px;
  margin-left: 1px;
  border: none;
  background: #eef4ff;
  border-radius: 5px;
  padding: 0 4px;
  cursor: pointer;
  vertical-align: super;
  line-height: 1.4;
  transition: background 0.2s;
}
.cite:hover {
  background: #dbeafe;
}

/* 滚动条美化 */
::-webkit-scrollbar {
  width: 8px;
  height: 8px;
}
::-webkit-scrollbar-thumb {
  background: #cbd5e1;
  border-radius: 8px;
}
::-webkit-scrollbar-thumb:hover {
  background: #94a3b8;
}
::-webkit-scrollbar-track {
  background: transparent;
}

/* 全局 toast */
.toast {
  position: fixed;
  top: 24px;
  left: 50%;
  transform: translateX(-50%);
  z-index: 999;
  background: #1e293b;
  color: #fff;
  padding: 10px 20px;
  border-radius: 10px;
  font-size: 14px;
  box-shadow: 0 8px 24px rgba(15, 23, 42, 0.25);
}
.toast-enter-active,
.toast-leave-active {
  transition: opacity 0.25s, transform 0.25s;
}
.toast-enter-from,
.toast-leave-to {
  opacity: 0;
  transform: translate(-50%, -10px);
}
</style>
