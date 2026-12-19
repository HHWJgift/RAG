<template>
  <div class="preview-page">
    <header class="preview-header">
      <div class="preview-title-box">
        <span class="preview-icon">📄</span>
        <div>
          <h2>{{ currentDoc.name }}</h2>
          <p class="header-sub">文档预览 · 阅读模式</p>
        </div>
      </div>
      <div class="preview-actions">
        <button class="btn-ghost" @click="handleDownload(currentDoc)">⬇️ 下载</button>
        <button class="back-chat-btn" @click="goChat">← 返回问答</button>
      </div>
    </header>
    <div class="preview-body">
      <div class="preview-card">
        <div class="preview-meta">
          <span>📄 {{ currentDoc.name }}</span>
          <span>预览内容</span>
        </div>
        <div v-if="previewAnchor" class="preview-locate">
          <span class="locate-tag">📍 引用定位</span>
          <span v-if="anchorChapter">第 {{ anchorChapter }} 章 · </span>
          <span v-if="anchorPage">第 {{ anchorPage }} 页</span>
          <span class="locate-frag" v-if="anchorChunk !== '' && anchorChunk != null">（片段 {{ anchorChunk }}）</span>
        </div>
        <div v-if="previewLoading" class="preview-state">预览加载中…</div>
        <div v-else-if="previewError" class="preview-state error">{{ previewError }}</div>
        <iframe v-else-if="previewUrl" :src="iframeSrc" class="preview-frame" title="文档预览"></iframe>
        <pre v-else v-html="highlightedContent"></pre>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useKnowledge } from '../composables/useKnowledgeBase'

const {
  currentDoc,
  previewContent,
  previewUrl,
  previewLoading,
  previewError,
  previewAnchor,
  handleDownload,
  goChat
} = useKnowledge()

function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
}

const anchorChapter = computed(() => previewAnchor.value?.chapter || '')
const anchorPage = computed(() => {
  const page = Number(previewAnchor.value?.page)
  return page > 0 ? page : ''
})
const anchorChunk = computed(() => previewAnchor.value?.chunk_index ?? '')

// PDF/图片：用 #page=N 让浏览器跳到引用所在页
const iframeSrc = computed(() => {
  const url = previewUrl.value
  if (!url) return url
  return anchorPage.value ? `${url}#page=${anchorPage.value}` : url
})

// 纯文本：把引用片段高亮出来（先整体转义，避免 XSS）
const highlightedContent = computed(() => {
  const content = escapeHtml(previewContent.value)
  const snippet = String(previewAnchor.value?.text || '').trim()
  if (!snippet) return content
  const escapedSnippet = escapeHtml(snippet)
  const index = content.indexOf(escapedSnippet)
  if (index === -1) return content
  return (
    content.slice(0, index) +
    '<mark class="cite-highlight">' +
    escapedSnippet +
    '</mark>' +
    content.slice(index + escapedSnippet.length)
  )
})
</script>

<style scoped>
.preview-page {
  width: 100%;
  height: 100%;
  display: flex;
  flex-direction: column;
}
.preview-header {
  flex-shrink: 0;
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px 28px;
  background: #ffffff;
  border-bottom: 1px solid #eef1f6;
}
.preview-title-box {
  display: flex;
  align-items: center;
  gap: 12px;
}
.preview-icon {
  width: 44px;
  height: 44px;
  border-radius: 14px;
  background: linear-gradient(135deg, #eff6ff, #f3e8ff);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 22px;
}
.preview-title-box h2 {
  font-size: 17px;
  font-weight: 600;
}
.header-sub {
  font-size: 12px;
  color: #94a3b8;
  margin-top: 2px;
  display: flex;
  align-items: center;
  gap: 6px;
}
.preview-actions {
  display: flex;
  gap: 10px;
}
.btn-ghost {
  border: 1px solid #e2e8f0;
  background: #fff;
  border-radius: 10px;
  padding: 9px 14px;
  cursor: pointer;
  color: #334155;
  font-size: 14px;
  transition: all 0.2s;
}
.btn-ghost:hover {
  background: #f1f5f9;
}
.back-chat-btn {
  border: none;
  background: linear-gradient(135deg, #2563eb, #3b82f6);
  border-radius: 10px;
  padding: 9px 16px;
  cursor: pointer;
  color: #fff;
  font-size: 14px;
  transition: all 0.2s;
}
.back-chat-btn:hover {
  opacity: 0.9;
}
.preview-body {
  flex: 1;
  width: 100%;
  overflow-y: auto;
  padding: 26px 28px;
}
.preview-card {
  background: #fff;
  border: 1px solid #eef1f6;
  border-radius: 20px;
  box-shadow: 0 6px 24px rgba(15, 23, 42, 0.06);
  max-width: 900px;
  margin: 0 auto;
  overflow: hidden;
}
.preview-meta {
  padding: 14px 24px;
  background: #f8fafc;
  border-bottom: 1px solid #eef1f6;
  font-size: 13px;
  color: #64748b;
  display: flex;
  justify-content: space-between;
}
.preview-card pre {
  padding: 28px;
  font-size: 15px;
  line-height: 1.9;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: inherit;
  color: #1e293b;
  margin: 0;
}
.preview-locate {
  padding: 12px 24px;
  background: #fffbeb;
  border-bottom: 1px solid #fde68a;
  font-size: 13px;
  color: #92400e;
}
.locate-tag {
  display: inline-block;
  background: #fef3c7;
  border-radius: 6px;
  padding: 2px 8px;
  margin-right: 8px;
  font-weight: 500;
}
.locate-frag {
  color: #b45309;
}
/* v-html 渲染的内容不带 scoped 标记，用 :deep 命中高亮标记 */
.preview-card :deep(.cite-highlight) {
  background: #fde68a;
  color: #78350f;
  border-radius: 3px;
  padding: 1px 2px;
}
.preview-state {
  padding: 48px 28px;
  text-align: center;
  font-size: 14px;
  color: #94a3b8;
}
.preview-state.error {
  color: #dc2626;
}
.preview-frame {
  display: block;
  width: 100%;
  height: 70vh;
  border: none;
  background: #f8fafc;
}

/* ===== 响应式 ===== */
@media (max-width: 1024px) {
  .preview-header,
  .preview-body {
    padding-left: 18px;
    padding-right: 18px;
  }
}
@media (max-width: 700px) {
  .preview-header,
  .preview-body {
    padding-left: 12px;
    padding-right: 12px;
  }
  .preview-title-box h2 {
    font-size: 15px;
  }
  .preview-card pre {
    padding: 16px;
    font-size: 14px;
  }
  .btn-ghost,
  .back-chat-btn {
    padding: 8px 10px;
    font-size: 13px;
  }
}
</style>
