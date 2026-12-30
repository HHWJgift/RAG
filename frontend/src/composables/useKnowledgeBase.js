import { ref, onMounted, onUnmounted, inject } from 'vue'
import { api, USE_MOCK } from '../api/knowledge'
import { useChat } from './useChat'
import { useDocuments } from './useDocuments'
import { usePreview } from './usePreview'
import { useTools } from './useTools'

// 用于在应用内注入/取出同一个状态仓库
export const knowledgeKey = Symbol('knowledge')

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

  // ========== 业务模块装配 ==========
  const preview = usePreview(showToast)
  const chat = useChat({ nextId, showToast })
  const documents = useDocuments({ showToast, preview })
  const tools = useTools()

  const { searchVisible, closeSearch, deleteConfirmVisible, loadDocuments } = documents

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

  // ===== 引用定位：从引用来源跳到原文预览 =====
  function locateCitation() {
    const citation = chat.activeCitation.value
    if (!citation) return
    const source = citation.source || {}
    const doc = {
      id: source.document_id,
      name: source.filename || source.name || source.source_path || '未知文档',
      source_type: source.source_type,
      source_url: source.source_url,
      source_path: source.source_path
    }
    const anchor = {
      chapter: source.chapter || '',
      page: source.page || 0,
      chunk_index: source.chunk_index,
      timestamp: source.timestamp ?? source.frame_pos,
      text: source.text || ''
    }
    chat.closeCitation()
    preview.openPreview(doc, anchor)
  }

  // ========== 键盘可访问性：Esc 关闭弹窗 ==========
  function onKeydown(e) {
    if (e.key !== 'Escape') return
    if (chat.activeCitation.value) chat.closeCitation()
    else if (tools.panelVisible.value) tools.closeToolPanel()
    else if (deleteConfirmVisible.value) deleteConfirmVisible.value = false
    else if (searchVisible.value) closeSearch()
    else if (userMenuVisible.value) closeUserMenu()
  }

  onMounted(() => {
    document.addEventListener('keydown', onKeydown)
    loadDocuments()
    checkHealth()
  })
  onUnmounted(() => {
    document.removeEventListener('keydown', onKeydown)
    preview.disposePreview()
    if (toastTimer) clearTimeout(toastTimer)
  })

  return {
    ...preview,
    ...documents,
    ...chat,
    ...tools,
    // 在线状态
    isOnline,
    checkHealth,
    // 用户菜单
    userMenuVisible,
    openUserMenu,
    closeUserMenu,
    onUserMenuAction,
    // 引用定位
    locateCitation,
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
