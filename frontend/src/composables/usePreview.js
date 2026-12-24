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
      const blob = USE_MOCK ? await mock.getDocument(doc.id) : await api.getDocument(doc.id)
      const type = String(blob?.type || '')
      const isDocx = /\.docx$/i.test(String(doc?.name || '')) || type.includes('wordprocessingml')
      if (isDocx) {
        // docx 是 zip 压缩包，按纯文本读会出现 PK... 乱码，改为提示下载
        previewError.value = 'DOCX 暂不支持在线预览，请点击「下载」查看文件内容'
      } else if (type.includes('pdf') || type.startsWith('image/')) {
        previewUrl.value = URL.createObjectURL(blob)
      } else {
        previewContent.value = typeof blob?.text === 'function' ? await blob.text() : String(blob || '')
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
