<template>
  <div v-if="visible" class="modal-mask" @click.self="closeCitation">
    <div class="modal-box" ref="boxRef" role="dialog" aria-modal="true" aria-labelledby="cite-modal-title" tabindex="-1">
      <div class="modal-head" id="cite-modal-title">
        <span class="modal-icon">📎</span>
        引用 [{{ activeCitation.index }}] · 原文片段
      </div>
      <div class="modal-body">
        <dl class="cite-meta">
          <div class="meta-row">
            <dt>来源文件</dt>
            <dd>{{ fileName }}</dd>
          </div>
          <div class="meta-row">
            <dt>章节</dt>
            <dd>{{ chapterText }}</dd>
          </div>
          <div class="meta-row">
            <dt>页码</dt>
            <dd>{{ pageText }}</dd>
          </div>
          <div class="meta-row">
            <dt>相关度</dt>
            <dd>{{ scoreText }}</dd>
          </div>
        </dl>
        <div class="cite-text">{{ originalText }}</div>
      </div>
      <div class="modal-foot">
        <button class="btn-cancel" @click="closeCitation">关闭</button>
        <button class="btn-primary" @click="locateCitation">定位到原文</button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useKnowledge } from '../composables/useKnowledgeBase'
import { useFocusTrap } from '../composables/useFocusTrap'

const { activeCitation, closeCitation, locateCitation } = useKnowledge()

const visible = computed(() => !!activeCitation.value)
const boxRef = ref(null)
useFocusTrap(visible, boxRef)

const source = computed(() => activeCitation.value?.source || {})
const fileName = computed(() => source.value.filename || source.value.name || '未知文件')
const chapterText = computed(() => source.value.chapter || '—')
const pageText = computed(() => (Number(source.value.page) > 0 ? `第 ${source.value.page} 页` : '—'))
const scoreText = computed(() => {
  const score = source.value.score
  return typeof score === 'number' ? score.toFixed(2) : '—'
})
const originalText = computed(() => source.value.text || '（无原文片段）')
</script>

<style scoped>
.modal-mask {
  position: fixed;
  inset: 0;
  background: rgba(15, 23, 42, 0.45);
  backdrop-filter: blur(2px);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 120;
}
.modal-box {
  width: 520px;
  max-width: calc(100vw - 32px);
  max-height: calc(100vh - 48px);
  overflow-y: auto;
  background: #fff;
  border-radius: 18px;
  box-shadow: 0 20px 50px rgba(15, 23, 42, 0.2);
}
.modal-head {
  padding: 18px 20px;
  font-weight: 600;
  font-size: 16px;
  display: flex;
  align-items: center;
  gap: 8px;
  border-bottom: 1px solid #eef1f6;
}
.modal-icon {
  display: inline-block;
  font-size: 16px;
}
.modal-body {
  padding: 18px 20px;
  font-size: 14px;
  color: #334155;
}
.cite-meta {
  margin: 0 0 14px;
}
.meta-row {
  display: flex;
  gap: 12px;
  padding: 5px 0;
  border-bottom: 1px dashed #eef1f6;
}
.meta-row:last-child {
  border-bottom: none;
}
.meta-row dt {
  width: 64px;
  flex-shrink: 0;
  color: #94a3b8;
}
.meta-row dd {
  margin: 0;
  word-break: break-all;
}
.cite-text {
  background: #f8fafc;
  border: 1px solid #eef1f6;
  border-radius: 12px;
  padding: 14px 16px;
  line-height: 1.8;
  white-space: pre-wrap;
  word-break: break-word;
  max-height: 45vh;
  overflow-y: auto;
}
.modal-foot {
  padding: 16px 20px;
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  border-top: 1px solid #eef1f6;
}
.btn-cancel {
  padding: 9px 18px;
  border: 1px solid #e2e8f0;
  background: #fff;
  border-radius: 10px;
  cursor: pointer;
  font-size: 14px;
}
.btn-primary {
  padding: 9px 18px;
  border: none;
  background: linear-gradient(135deg, #2563eb, #3b82f6);
  color: #fff;
  border-radius: 10px;
  cursor: pointer;
  font-size: 14px;
  transition: opacity 0.2s;
}
.btn-primary:hover {
  opacity: 0.9;
}
@media (max-width: 700px) {
  .modal-box {
    width: calc(100vw - 24px);
  }
}
</style>
