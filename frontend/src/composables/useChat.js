import { ref, nextTick, watch } from 'vue'
import {
  api,
  mock,
  USE_MOCK,
  formatTimestamp,
  friendlyQueryError,
  sourceTypeLabel
} from '../api/knowledge'
import { authStore } from './useAuth'

const CHAT_STORAGE_PREFIX = 'rag-ui-messages:'
export const MAX_QUESTION_LENGTH = 500

// 聊天记录按账号隔离，避免换账号读到同一份；未登录时用 anonymous 兜底
function chatStorageKey(user) {
  const id = user?.id ?? user?.username
  return `${CHAT_STORAGE_PREFIX}${id ?? 'anonymous'}`
}

function extractError(err, fallback) {
  const data = err?.response?.data
  if (typeof data === 'string') return data
  return data?.detail || data?.message || err?.message || fallback
}

// 聊天记录持久化时只保留纯数据字段，避免把函数/响应式对象一并序列化
function loadStoredMessages(user) {
  try {
    const raw = localStorage.getItem(chatStorageKey(user))
    const parsed = raw ? JSON.parse(raw) : []
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

export function useChat({ nextId, showToast }) {
  // ========== 聊天模块 ==========
  const scrollRef = ref(null)
  const questionText = ref('')
  const isWaiting = ref(false)
  const requestFailed = ref(false)
  // 检索模式：rag / graphrag，默认 rag 保持现状（检索通道维度）
  const retrievalMode = ref('rag')
  // 问答模式：auto / file / database，默认自动判断（取数来源维度，与检索模式独立）
  const answerMode = ref('auto')
  // 引用弹窗状态（提前声明，供账号切换时重置）
  const activeCitation = ref(null)

  // 当前账号对应的存储 key，账号切换时更新
  let storageKey = chatStorageKey(authStore.user.value)

  // 初始不写死示例消息；有本地缓存时恢复，欢迎卡片仅在无消息时显示
  const messages = ref(loadStoredMessages(authStore.user.value))
  // 聊天记录持久化：刷新后不丢失
  watch(
    messages,
    (value) => {
      try {
        localStorage.setItem(storageKey, JSON.stringify(value))
      } catch {
        // 隐私模式等场景下 localStorage 不可用时静默忽略
      }
    },
    { deep: true }
  )

  // 账号切换/退出登录：切到对应账号的记录；退出时清掉当前账号的本地缓存
  watch(
    () => authStore.user.value?.id ?? authStore.user.value?.username ?? null,
    (userId, previousUserId) => {
      const oldKey = storageKey
      storageKey = chatStorageKey(authStore.user.value)
      activeCitation.value = null
      if (userId == null && previousUserId != null) {
        try {
          localStorage.removeItem(oldKey)
        } catch {
          // 忽略 localStorage 不可用
        }
        messages.value = []
      } else if (userId != null && userId !== previousUserId) {
        messages.value = loadStoredMessages(authStore.user.value)
      }
    }
  )

  async function scrollBottom() {
    await nextTick()
    if (scrollRef.value) {
      scrollRef.value.scrollTop = scrollRef.value.scrollHeight
    }
  }

  // 把 sources 统一格式化成文字：兼容字符串数组和对象数组，附来源类型与时间戳
  function formatSources(sources) {
    if (!Array.isArray(sources)) return ''
    return sources
      .map((item) => {
        if (typeof item === 'string') return item
        if (item && typeof item === 'object') {
          const name = item.name || item.title || item.fileName || item.source_path || item.source_url || ''
          const parts = [name]
          if (item.source_type) parts.push(sourceTypeLabel(item.source_type))
          const ts = formatTimestamp(item.timestamp ?? item.frame_pos)
          if (ts) parts.push(`${ts}`)
          return parts.filter(Boolean).join(' · ')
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
      .replace(
        /\[(\d+)\]/g,
        '<button type="button" class="cite" data-cite="$1" aria-label="查看引用 $1">[$1]</button>'
      )
  }

  // 只负责请求并追加 AI 回答，不插入用户消息（重试复用它，避免重复）
  async function requestAnswer(question) {
    requestFailed.value = false
    isWaiting.value = true
    await scrollBottom()

    try {
      // mock 模式与真实后端走同一套逻辑，仅数据来源不同
      const res = USE_MOCK
        ? await mock.askQuestion(question, undefined, retrievalMode.value, answerMode.value)
        : await api.askQuestion(question, undefined, retrievalMode.value, answerMode.value)
      messages.value.push({
        id: nextId(),
        role: 'assistant',
        content: res.answer,
        sources: res.sources || [],
        retrieval_mode: res.retrieval_mode || retrievalMode.value,
        graph_provenance: res.graph_provenance || null,
        answer_mode: res.answer_mode || answerMode.value,
        resolved_mode: res.resolved_mode || 'file',
        query_result: res.query_result || null,
        query_basis: res.query_basis || null,
        query_notice: res.query_notice || null
      })
    } catch (err) {
      console.error(err)
      requestFailed.value = true
      // 数据库问答的 5 类错误码转业务化提示，不展示原始技术报错
      showToast(answerMode.value === 'database' ? friendlyQueryError(err) : extractError(err, '回答失败，请重试'))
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

  // 清空聊天记录（同时清除当前账号的持久化缓存）
  function clearMessages() {
    messages.value = []
    activeCitation.value = null
    try {
      localStorage.removeItem(storageKey)
    } catch {
      // 忽略 localStorage 不可用
    }
  }

  // 点击回答里的 [n]：n 从 1 开始，对应 sources[n-1]
  function openCitation(index, msg) {
    const source = msg?.sources?.[index - 1]
    if (!source) return
    activeCitation.value = { index, source }
  }

  function closeCitation() {
    activeCitation.value = null
  }

  // 事件委托：点击回答区域时，若点到 [n] 按钮则打开对应引用
  function onBubbleClick(event, msg) {
    const btn = event.target?.closest?.('[data-cite]')
    if (!btn) return
    const index = Number(btn.getAttribute('data-cite'))
    if (Number.isInteger(index) && index > 0) openCitation(index, msg)
  }

  return {
    scrollRef,
    questionText,
    isWaiting,
    requestFailed,
    retrievalMode,
    answerMode,
    messages,
    formatSources,
    renderMarkdown,
    handleSend,
    retrySend,
    quickAsk,
    clearMessages,
    activeCitation,
    openCitation,
    closeCitation,
    onBubbleClick,
    maxQuestionLength: MAX_QUESTION_LENGTH
  }
}
