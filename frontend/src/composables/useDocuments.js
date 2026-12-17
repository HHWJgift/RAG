import { ref, computed } from 'vue'
import { api, mock, USE_MOCK } from '../api/knowledge'

export function useDocuments({ nextId, showToast, preview }) {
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

  // 加载文档列表：mock 模式用内置数据，真实模式请求后端
  async function loadDocuments() {
    docLoading.value = true
    docError.value = ''
    try {
      docList.value = USE_MOCK ? await mock.getDocuments() : await api.getDocuments()
    } catch (err) {
      console.error(err)
      docError.value = '文档加载失败'
      docList.value = []
    } finally {
      docLoading.value = false
    }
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
      const idx = docList.value.findIndex((d) => d.id === target.id)
      if (idx > -1) docList.value.splice(idx, 1)
      if (preview.currentDoc.value.id === target.id) {
        preview.rightView.value = 'chat'
      }
      deleteConfirmVisible.value = false
      toDeleteDoc.value = null
    } catch (err) {
      console.error(err)
      showToast('删除失败，请重试')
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

    let added = 0
    let rejected = 0
    for (const file of files) {
      if (file.size > MAX_FILE_SIZE) {
        rejected++
        continue
      }
      if (USE_MOCK) {
        // mock 模式：沿用本地预览文案
        docList.value.push({
          id: nextId(),
          name: file.name,
          previewText: `【${file.name}】\n\n这里是该文档解析后的正文内容，后端接入后会展示真实文档文本。`
        })
        added++
      } else {
        // 真实模式：走上传接口，成功后重新拉取列表
        try {
          const formData = new FormData()
          formData.append('file', file)
          await api.uploadDocument(formData)
          added++
        } catch {
          rejected++
        }
      }
    }

    if (!USE_MOCK && added) await loadDocuments()
    e.target.value = ''
    let tip = ''
    if (added) tip += `成功${added ? '添加' : ''} ${added} 个文档`
    if (rejected) tip += `${tip ? '，' : ''}${rejected} 个文件超过 50MB 或上传失败`
    showToast(tip || '未选择有效文件')
  }

  return {
    fileInput,
    searchVisible,
    searchKey,
    filterDocList,
    openSearch,
    doSearch,
    closeSearch,
    docList,
    docLoading,
    docError,
    loadDocuments,
    deleteConfirmVisible,
    toDeleteDoc,
    confirmDelete,
    doDelete,
    triggerUpload,
    handleFileSelect
  }
}
