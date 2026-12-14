import { ref, computed, nextTick, onMounted, onUnmounted, inject, watch } from 'vue'
import { api, mock, USE_MOCK } from '../api/knowledge'

// 用于在应用内注入/取出同一个状态仓库
export const knowledgeKey = Symbol('knowledge')

const CHAT_STORAGE_KEY = 'rag-ui-messages'
const MAX_QUESTION_LENGTH = 2000
// 聊天记录持久化时只保留纯数据字段，避免把函数/响应式对象一并序列化
function loadStoredMessages() {
  try {
    const raw = localStorage.getItem(CHAT_STORAGE_KEY)
    const parsed = raw ? JSON.parse(raw) : []
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

/**
 * 创建知识库应用的共享状态与逻辑（整个应用只调用一次）。
 * 所有界面组件通过 useKnowledge() 取用，各自只负责模板和样式。
 */
export function createKnowledgeBase() {
  // ========== 通用工具 ==========
  // 用递增序号生成唯一 ID，避免 Date.now() 在同一毫秒内撞号
  let idSeed = Date.now()
  function nextId() {
    return ++idSeed
  }

  // 轻量提示，替代阻塞式的 alert
  const toastText = ref('')
  let toastTimer = null
  function showToast(text) {
    toastText.value = text
    if (toastTimer) clearTimeout(toastTimer)
    toastTimer = setTimeout(() => {
      toastText.value = ''
    }, 3000)
  }

  // ========== 视图切换 ==========
  const rightView = ref('chat')
  const currentDoc = ref({})
  const fileInput = ref(null)

  // ========== 后端在线状态（A9） ==========
  // mock 模式下固定在线；真实模式下由 checkHealth() 探测结果决定
  const isOnline = ref(true)
  async function checkHealth() {
    if (USE_MOCK) {
      isOnline.value = true
      return true
    }
    try {
      await api.checkHealth()
      isOnline.value = true
    } catch {
      isOnline.value = false
    }
    return isOnline.value
  }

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

  // ========== 用户头像下拉 ==========
  const userMenuVisible = ref(false)
  function openUserMenu() {
    userMenuVisible.value = !userMenuVisible.value
  }
  function closeUserMenu() {
    userMenuVisible.value = false
  }
  function onUserMenuAction(name) {
    userMenuVisible.value = false
    showToast(`${name}功能开发中`)
  }

  // ========== 聊天模块 ==========
  const scrollRef = ref(null)
  const questionText = ref('')
  const isWaiting = ref(false)
  const requestFailed = ref(false)

  // 初始不写死示例消息；有本地缓存时恢复，欢迎卡片仅在无消息时显示
  const messages = ref(loadStoredMessages())
  // 聊天记录持久化：刷新后不丢失
  watch(
    messages,
    (value) => {
      try {
        localStorage.setItem(CHAT_STORAGE_KEY, JSON.stringify(value))
      } catch {
        // 隐私模式等场景下 localStorage 不可用时静默忽略
      }
    },
    { deep: true }
  )

  async function scrollBottom() {
    await nextTick()
    if (scrollRef.value) {
      scrollRef.value.scrollTop = scrollRef.value.scrollHeight
    }
  }

  // 把 sources 统一格式化成文字：兼容字符串数组和对象数组
  function formatSources(sources) {
    if (!Array.isArray(sources)) return ''
    return sources
      .map((item) => {
        if (typeof item === 'string') return item
        if (item && typeof item === 'object') {
          return item.name || item.title || item.fileName || ''
        }
        return String(item)
      })
      .filter(Boolean)
      .join('、')
  }

  // 轻量 Markdown 渲染：支持 **加粗**、列表和 [n] 引用标记
  function renderMarkdown(text) {
    const escaped = String(text ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
    const lines = escaped.split('\n')
    let html = ''
    let inList = false
    for (const line of lines) {
      const listMatch = line.match(/^\s*[-*]\s+(.*)$/)
      if (listMatch) {
        if (!inList) {
          html += '<ul>'
          inList = true
        }
        html += `<li>${inlineMarkdown(listMatch[1])}</li>`
      } else {
        if (inList) {
          html += '</ul>'
          inList = false
        }
        if (line.trim()) html += `<p>${inlineMarkdown(line)}</p>`
      }
    }
    if (inList) html += '</ul>'
    return html
  }
  function inlineMarkdown(text) {
    return text
      .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
      .replace(/\[(\d+)\]/g, '<sup class="cite">[$1]</sup>')
  }

  // 只负责请求并追加 AI 回答，不插入用户消息（重试复用它，避免重复）
  async function requestAnswer(question) {
    requestFailed.value = false
    isWaiting.value = true
    await scrollBottom()

    try {
      // mock 模式与真实后端走同一套逻辑，仅数据来源不同
      const res = USE_MOCK ? await mock.askQuestion() : await api.askQuestion(question)
      messages.value.push({
        id: nextId(),
        role: 'assistant',
        content: res.answer,
        sources: res.sources || []
      })
    } catch (err) {
      console.error(err)
      requestFailed.value = true
    } finally {
      isWaiting.value = false
      await scrollBottom()
    }
  }

  async function handleSend() {
    const q = questionText.value.trim()
    if (!q || isWaiting.value) return
    if (q.length > MAX_QUESTION_LENGTH) {
      showToast(`问题不能超过 ${MAX_QUESTION_LENGTH} 字`)
      return
    }

    messages.value.push({ id: nextId(), role: 'user', content: q, sources: [] })
    questionText.value = ''
    await requestAnswer(q)
  }

  async function retrySend() {
    const lastUserMsg = [...messages.value].reverse().find((m) => m.role === 'user')
    if (lastUserMsg) {
      await requestAnswer(lastUserMsg.content)
    }
  }

  function quickAsk(text) {
    questionText.value = text
    handleSend()
  }

  // ========== 文档列表模块 ==========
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
      if (currentDoc.value.id === target.id) {
        rightView.value = 'chat'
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

  // ========== 键盘可访问性：Esc 关闭弹窗 ==========
  function onKeydown(e) {
    if (e.key !== 'Escape') return
    if (deleteConfirmVisible.value) deleteConfirmVisible.value = false
    else if (searchVisible.value) closeSearch()
    else if (userMenuVisible.value) closeUserMenu()
  }
  // 清空聊天记录（同时清除持久化缓存）
  function clearMessages() {
    messages.value = []
    try {
      localStorage.removeItem(CHAT_STORAGE_KEY)
    } catch {
      // 忽略 localStorage 不可用
    }
  }

  onMounted(() => {
    document.addEventListener('keydown', onKeydown)
    loadDocuments()
    checkHealth()
  })
  onUnmounted(() => {
    document.removeEventListener('keydown', onKeydown)
    if (toastTimer) clearTimeout(toastTimer)
  })

  return {
    // 视图
    rightView,
    currentDoc,
    fileInput,
    // 在线状态
    isOnline,
    checkHealth,
    // 搜索
    searchVisible,
    searchKey,
    filterDocList,
    openSearch,
    doSearch,
    closeSearch,
    // 用户菜单
    userMenuVisible,
    openUserMenu,
    closeUserMenu,
    onUserMenuAction,
    // 聊天
    scrollRef,
    questionText,
    isWaiting,
    requestFailed,
    messages,
    formatSources,
    renderMarkdown,
    handleSend,
    retrySend,
    quickAsk,
    clearMessages,
    maxQuestionLength: MAX_QUESTION_LENGTH,
    // 文档
    docList,
    docLoading,
    docError,
    loadDocuments,
    openPreview,
    goChat,
    handleDownload,
    deleteConfirmVisible,
    toDeleteDoc,
    confirmDelete,
    doDelete,
    triggerUpload,
    handleFileSelect,
    // 提示
    toastText
  }
}

/** 组件中取用共享状态 */
export function useKnowledge() {
  const store = inject(knowledgeKey)
  if (!store) {
    throw new Error('useKnowledge() 必须在 App.vue 通过 provide 注入后使用')
  }
  return store
}
