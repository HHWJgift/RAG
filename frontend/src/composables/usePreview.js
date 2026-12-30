import { ref } from 'vue'
import { api, mock, USE_MOCK } from '../api/knowledge'

function extractError(err, fallback) {
  const data = err?.response?.data
  if (typeof data === 'string') return data
  return data?.detail || data?.message || err?.message || fallback
}

function revokeObjectUrl(url) {
  if (url && typeof URL.revokeObjectURL === 'function') URL.revokeObjectURL(url)
}

export function usePreview(showToast = () => {}) {
  // ========== 视图切换 ==========
  const rightView = ref('chat')
  const currentDoc = ref({})
  const previewContent = ref('')
  const previewUrl = ref('')
  const previewLoading = ref(false)
  const previewError = ref('')
  // 引用定位锚点：{ chapter, page, chunk_index, text }，来自被点开的引用来源
  const previewAnchor = ref(null)

  function resetPreview() {
    revokeObjectUrl(previewUrl.value)
    previewUrl.value = ''
    previewContent.value = ''
    previewError.value = ''
  }

  async function loadPreview(doc) {
    resetPreview()
    previewLoading.value = true
    try {
      const name = String(doc?.name || '')
      const isDocx = /\.docx$/i.test(name)
      if (isDocx) {
        // docx 是 zip 压缩包，按纯文本读会乱码；改由后端解析成 text/plain 正文后在线展示
        const res = USE_MOCK
          ? await mock.getDocumentPreview(doc.id)
          : await api.getDocumentPreview(doc.id)
        previewContent.value = typeof res === 'string' ? res : '（该文档未解析出正文内容）'
      } else {
        const blob = USE_MOCK ? await mock.getDocument(doc.id) : await api.getDocument(doc.id)
        const type = String(blob?.type || '')
        const ext = name.split('.').pop().toLowerCase()
        const isMedia =
          ['jpg', 'jpeg', 'png', 'webp', 'mp4', 'mov', 'mp3', 'wav', 'm4a'].includes(ext)
        if (
          isMedia ||
          type.includes('pdf') ||
          type.startsWith('image/') ||
          type.startsWith('video/') ||
          type.startsWith('audio/')
        ) {
          previewUrl.value = URL.createObjectURL(blob)
        } else {
          previewContent.value = typeof blob?.text === 'function' ? await blob.text() : String(blob || '')
        }
      }
    } catch (err) {
      console.error(err)
      previewError.value = extractError(err, '预览加载失败')
    } finally {
      previewLoading.value = false
    }
  }

  async function openPreview(doc, anchor = null) {
    previewAnchor.value = anchor
    currentDoc.value = doc
    rightView.value = 'preview'
    await loadPreview(doc)
  }

  function goChat() {
    previewAnchor.value = null
    resetPreview()
    rightView.value = 'chat'
  }

  async function handleDownload(doc) {
    try {
      // 真实模式请求文件流；mock 模式返回同结构 Blob
      const blob = USE_MOCK
        ? await mock.getDocument(doc.id, true)
        : await api.getDocument(doc.id, true)
      const tempUrl = URL.createObjectURL(blob)
      const aTag = document.createElement('a')
      aTag.href = tempUrl
      aTag.download = doc.name || 'document'
      document.body.appendChild(aTag)
      aTag.click()
      document.body.removeChild(aTag)
      URL.revokeObjectURL(tempUrl)
    } catch (err) {
      console.error(err)
      showToast(extractError(err, '下载失败，请重试'))
    }
  }

  return {
    rightView,
    currentDoc,
    previewContent,
    previewUrl,
    previewLoading,
    previewError,
    previewAnchor,
    openPreview,
    goChat,
    handleDownload,
    disposePreview: resetPreview
  }
}
