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
            <dt>来源类型</dt>
            <dd>{{ sourceTypeText }}</dd>
          </div>
          <div class="meta-row">
            <dt>来源文件</dt>
            <dd>{{ fileName }}</dd>
          </div>
          <div class="meta-row" v-if="sourceAddressText !== fileName">
            <dt>来源地址</dt>
            <dd class="addr">{{ sourceAddressText }}</dd>
          </div>
          <div class="meta-row" v-if="locationText">
            <dt>位置</dt>
            <dd>{{ locationText }}</dd>
          </div>
          <div class="meta-row">
            <dt>相关度</dt>
            <dd>{{ scoreText }}</dd>
          </div>
        </dl>
        <div class="cite-text">{{ originalText }}</div>
        <div v-if="mediaKind === 'image'" class="media-block">
          <img :src="mediaUrl" :alt="fileName" class="media-img" />
        </div>
        <div v-else-if="mediaKind === 'media'" class="media-block">
          <video v-if="isVideo" :src="mediaUrl" controls class="media-video"></video>
          <audio v-else :src="mediaUrl" controls class="media-audio"></audio>
          <button class="media-download" @click="downloadMedia">下载原文件</button>
        </div>
      </div>
      <div class="modal-foot">
        <button class="btn-cancel" @click="closeCitation">关闭</button>
        <button class="btn-primary" @click="locateCitation">定位到原文</button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, ref, watch, onUnmounted } from 'vue'
import { useKnowledge } from '../composables/useKnowledgeBase'
import { useFocusTrap } from '../composables/useFocusTrap'
import {
  api,
  mock,
  USE_MOCK,
  getFileCategory,
  sourceAddress,
  sourceLocationText,
  sourceTypeLabel
} from '../api/knowledge'

const { activeCitation, closeCitation, locateCitation, handleDownload } = useKnowledge()

const visible = computed(() => !!activeCitation.value)
const boxRef = ref(null)
useFocusTrap(visible, boxRef)

const source = computed(() => activeCitation.value?.source || {})
const fileName = computed(() => source.value.filename || source.value.name || '未知文件')
const sourceTypeText = computed(() => sourceTypeLabel(source.value.source_type))
const sourceAddressText = computed(() => sourceAddress(source.value))
const locationText = computed(() => sourceLocationText(source.value))
const scoreText = computed(() => {
  const score = source.value.score
  return typeof score === 'number' ? score.toFixed(2) : '—'
})
const originalText = computed(() => source.value.text || '（无原文片段）')

// 图片原图 / 音视频播放：按需拉取原文件流
const mediaUrl = ref('')
const mediaName = computed(() => source.value.source_path || source.value.filename || '')
const mediaKind = computed(() => getFileCategory(mediaName.value))
const isVideo = computed(() => /\.(mp4|mov|webm)$/i.test(mediaName.value))

function revokeMediaUrl() {
  if (mediaUrl.value && typeof URL.revokeObjectURL === 'function') {
    URL.revokeObjectURL(mediaUrl.value)
  }
  mediaUrl.value = ''
}

watch(
  () => activeCitation.value?.source,
  async (src) => {
    revokeMediaUrl()
    const docId = src?.document_id
    const name = src?.source_path || src?.filename || ''
    const kind = getFileCategory(name)
    if (docId == null || kind === 'document') return
    try {
      const blob = USE_MOCK ? await mock.getDocument(docId) : await api.getDocument(docId)
      mediaUrl.value = URL.createObjectURL(blob)
    } catch (err) {
      console.error(err)
    }
  },
  { immediate: true }
)

function downloadMedia() {
  handleDownload({ id: source.value.document_id, name: fileName.value })
}

onUnmounted(revokeMediaUrl)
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
.meta-row dd.addr {
  color: #2563eb;
}
.media-block {
  margin-top: 14px;
  padding: 12px;
  background: #f8fafc;
  border: 1px solid #eef1f6;
  border-radius: 12px;
  text-align: center;
}
.media-img,
.media-video {
  max-width: 100%;
  max-height: 40vh;
  border-radius: 8px;
}
.media-audio {
  width: 100%;
}
.media-download {
  display: block;
  margin: 10px auto 0;
  padding: 7px 14px;
  border: 1px solid #e2e8f0;
  background: #fff;
  border-radius: 8px;
  cursor: pointer;
  font-size: 13px;
  color: #2563eb;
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
