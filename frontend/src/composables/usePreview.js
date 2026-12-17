import { ref } from 'vue'

export function usePreview() {
  // ========== 视图切换 ==========
  const rightView = ref('chat')
  const currentDoc = ref({})

  function openPreview(doc) {
    currentDoc.value = doc
    rightView.value = 'preview'
  }

  function goChat() {
    rightView.value = 'chat'
  }

  function handleDownload(doc) {
    // 内容是纯文本预览，按 .txt 下载，避免“.pdf 扩展名 + 文本内容”打不开
    const blob = new Blob([doc.previewText], { type: 'text/plain;charset=utf-8' })
    const tempUrl = URL.createObjectURL(blob)
    const aTag = document.createElement('a')
    aTag.href = tempUrl
    const textName = doc.name.replace(/\.[^.]+$/, '') + '.txt'
    aTag.download = textName
    document.body.appendChild(aTag)
    aTag.click()
    document.body.removeChild(aTag)
    URL.revokeObjectURL(tempUrl)
  }

  return {
    rightView,
    currentDoc,
    openPreview,
    goChat,
    handleDownload
  }
}
