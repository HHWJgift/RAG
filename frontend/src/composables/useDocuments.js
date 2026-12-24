import { ref, computed } from 'vue'
import { api, mock, USE_MOCK } from '../api/knowledge'

function extractError(err, fallback) {
  const data = err?.response?.data
  if (typeof data === 'string') return data
  return data?.detail || data?.message || err?.message || fallback
}

export function useDocuments({ showToast, preview }) {
  // ========== 搜索功能 ==========
  const searchVisible = ref(false)
  const searchKey = ref('') // 输入框里的临时搜索词
  const appliedSearchKey = ref('') // 已应用的搜索词，只有点“搜索”才更新
  const filterDocList = computed(() => {
    const key = appliedSearchKey.value.trim().toLowerCase()
    if (!key) return docList.value
    return docList.value.filter((item) => item.name.toLowerCase().includes(key))
  })
  function openSearch() {
    searchKey.value = appliedSearchKey.value
    searchVisible.value = true
  }
  function doSearch() {
    appliedSearchKey.value = searchKey.value
    searchVisible.value = false
  }
  function closeSearch() {
    searchKey.value = ''
    appliedSearchKey.value = ''
    searchVisible.value = false
  }

  // ========== 文档列表模块 ==========
  const fileInput = ref(null)
  const docList = ref([])
  const docLoading = ref(false)
  const docError = ref('')
  // 是否显示历史版本（旧版 is_current=false）
  const showHistory = ref(false)

  // 加载文档列表：mock 模式用内置数据，真实模式请求后端
  async function loadDocuments() {
    docLoading.value = true
    docError.value = ''
    const params = { show_all: showHistory.value }
    try {
      docList.value = USE_MOCK ? await mock.getDocuments(params) : await api.getDocuments(params)
    } catch (err) {
      console.error(err)
      docError.value = extractError(err, '文档加载失败')
      docList.value = []
    } finally {
      docLoading.value = false
    }
  }

  // 切换“显示历史版本”后重新拉取列表
  function toggleHistory() {
    showHistory.value = !showHistory.value
    return loadDocuments()
  }

  const deleteConfirmVisible = ref(false)
  const toDeleteDoc = ref(null)

  function confirmDelete(doc) {
    toDeleteDoc.value = doc
    deleteConfirmVisible.value = true
  }

  async function doDelete() {
    const target = toDeleteDoc.value
    if (!target) return
    try {
      // 真实模式下先通知后端，成功后再更新界面
      if (!USE_MOCK) await api.deleteDocument(target.id)
      else await mock.deleteDocument(target.id)
      const idx = docList.value.findIndex((d) => d.id === target.id)
      if (idx > -1) docList.value.splice(idx, 1)
      if (preview.currentDoc.value.id === target.id) {
        preview.rightView.value = 'chat'
      }
      deleteConfirmVisible.value = false
      toDeleteDoc.value = null
    } catch (err) {
      console.error(err)
      showToast(extractError(err, '删除失败，请重试'))
    }
  }

  function triggerUpload() {
    if (fileInput.value) {
      fileInput.value.click()
    }
  }

  const MAX_FILE_SIZE = 50 * 1024 * 1024 // 50MB
  async function handleFileSelect(e) {
    const files = Array.from(e.target.files || [])
    if (!files.length) return

    const validFiles = files.filter((file) => file.size <= MAX_FILE_SIZE)
    let oversize = files.length - validFiles.length
    let added = 0
    let uploadError = ''
    const failedDetails = [] // 后端逐项返回的失败：文件名 + 原因

    if (validFiles.length) {
      try {
        if (USE_MOCK) {
          // mock 模式：按约定表结构返回上传结果，再补成列表项
          const results = await mock.uploadDocument(validFiles)
          results.forEach((result, index) => {
            docList.value.push({
              id: result.document_id,
              name: result.filename,
              previewText: `【${result.filename}】\n\n这里是该文档解析后的正文内容，后端接入后会展示真实文档文本。`,
              size: validFiles[index]?.size ?? 0,
              version: 1,
              is_current: true,
              created_at: new Date().toISOString()
            })
          })
          added = results.filter((result) => result.status === 'ok').length
        } else {
          // 真实模式：按约定表用一个请求传多个文件，字段名为 files
          const formData = new FormData()
          validFiles.forEach((file) => formData.append('files', file))
          const results = await api.uploadDocument(formData)
          if (Array.isArray(results)) {
            results.forEach((result, index) => {
              if (result.status === 'ok' || result.status === 'success') {
                added++
              } else {
                const name = result.filename || validFiles[index]?.name || '未知文件'
                const reason = result.error || result.message || result.status || '上传失败'
                failedDetails.push(`${name}（${reason}）`)
              }
            })
          } else {
            added = validFiles.length
          }
        }
      } catch (err) {
        console.error(err)
        uploadError = extractError(err, '上传失败')
        oversize = 0
        failedDetails.push(...validFiles.map((file) => `${file.name}（${uploadError}）`))
      }
    }

    if (!USE_MOCK && added) await loadDocuments()
    e.target.value = ''
    let tip = ''
    if (added) tip += `成功添加 ${added} 个文档`
    if (oversize) tip += `${tip ? '，' : ''}${oversize} 个文件超过 50MB`
    if (failedDetails.length) {
      tip += `${tip ? '，' : ''}${failedDetails.length} 个文件上传失败：${failedDetails.join('；')}`
    }
    showToast(tip || '未选择有效文件')
  }

  return {
    fileInput,
    searchVisible,
    searchKey,
    appliedSearchKey,
    filterDocList,
    openSearch,
    doSearch,
    closeSearch,
    docList,
    docLoading,
    docError,
    showHistory,
    toggleHistory,
    loadDocuments,
    deleteConfirmVisible,
    toDeleteDoc,
    confirmDelete,
    doDelete,
    triggerUpload,
    handleFileSelect
  }
}
