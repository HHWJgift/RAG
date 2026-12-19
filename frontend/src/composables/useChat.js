import { ref, nextTick, watch } from 'vue'
import { api, mock, USE_MOCK } from '../api/knowledge'

const CHAT_STORAGE_KEY = 'rag-ui-messages'
export const MAX_QUESTION_LENGTH = 500

function extractError(err, fallback) {
  const data = err?.response?.data
  if (typeof data === 'string') return data
  return data?.detail || data?.message || err?.message || fallback
}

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

export function useChat({ nextId, showToast }) {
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
      showToast(extractError(err, '回答失败，请重试'))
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

  // 清空聊天记录（同时清除持久化缓存）
  function clearMessages() {
    messages.value = []
    activeCitation.value = null
    try {
      localStorage.removeItem(CHAT_STORAGE_KEY)
    } catch {
      // 忽略 localStorage 不可用
    }
  }

  // ===== 引用弹窗状态 =====
  // 当前点开的引用：{ index, source }，source 为 sources 中对应的条目
  const activeCitation = ref(null)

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
