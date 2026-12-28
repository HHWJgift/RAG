import { computed, ref } from 'vue'
import { api, getErrorMessage, mock, USE_MOCK } from '../api/knowledge'

const INVOKE_TIMEOUT_MS = 60000

export function useTools() {
  const panelVisible = ref(false)
  const tools = ref([])
  const toolsLoading = ref(false)
  const toolsError = ref('')
  const selectedName = ref('')
  const formValues = ref({})
  const running = ref(false)
  const result = ref(null) // { tool, status, result_type, data, error, elapsed_ms }
  const loadError = ref('')
  let loaded = false
  let abortController = null
  let timer = null

  const selectedTool = computed(() => tools.value.find((t) => t.name === selectedName.value) || null)

  function resetResult() {
    result.value = null
    loadError.value = ''
  }

  function initForm(tool) {
    const values = {}
    ;(tool?.params || []).forEach((p) => {
      values[p.name] = p.type === 'select' ? (p.options?.[0] ?? '') : ''
    })
    formValues.value = values
  }

  function selectTool(name) {
    selectedName.value = name
    initForm(tools.value.find((t) => t.name === name))
    resetResult()
  }

  async function loadTools() {
    if (loaded) return
    toolsLoading.value = true
    toolsError.value = ''
    try {
      const res = USE_MOCK ? await mock.getTools() : await api.getTools()
      tools.value = res.items ?? []
      if (tools.value.length) selectTool(tools.value[0].name)
      loaded = true
    } catch (err) {
      toolsError.value = getErrorMessage(err, '工具清单加载失败')
    } finally {
      toolsLoading.value = false
    }
  }

  function openToolPanel() {
    panelVisible.value = true
    loadTools()
  }

  function closeToolPanel() {
    panelVisible.value = false
  }

  function cancelInvoke() {
    if (abortController) abortController.abort()
    if (timer) clearTimeout(timer)
    abortController = null
    timer = null
    running.value = false
    loadError.value = '已取消本次工具调用'
  }

  function cleanup() {
    if (timer) clearTimeout(timer)
    if (abortController) abortController.abort()
    timer = null
    abortController = null
    running.value = false
  }

  async function invokeTool() {
    const tool = selectedTool.value
    if (!tool || running.value) return
    resetResult()
    // 前端必填校验，避免空跑
    for (const p of tool.params || []) {
      const v = formValues.value[p.name]
      if (p.required && (v == null || String(v).trim() === '')) {
        loadError.value = `请填写必填参数：${p.label}`
        return
      }
    }
    running.value = true
    const started = Date.now()
    const payload = { ...formValues.value }
    abortController = new AbortController()
    timer = setTimeout(() => {
      if (abortController) abortController.abort()
      running.value = false
      loadError.value = `调用超时（超过 ${INVOKE_TIMEOUT_MS / 1000} 秒），请重试`
    }, INVOKE_TIMEOUT_MS)
    try {
      const res = USE_MOCK
        ? await mock.invokeTool(tool.name, payload)
        : await api.invokeTool(tool.name, payload)
      result.value = { tool: tool.label, tool_name: tool.name, ...res, elapsed_ms: Date.now() - started }
    } catch (err) {
      if (err?.name !== 'CanceledError' && err?.code !== 'ERR_CANCELED') {
        result.value = {
          tool: tool.label,
          tool_name: tool.name,
          status: 'error',
          error: getErrorMessage(err, '工具调用失败'),
          elapsed_ms: Date.now() - started
        }
      }
    } finally {
      if (timer) clearTimeout(timer)
      timer = null
      abortController = null
      running.value = false
    }
  }

  return {
    panelVisible,
    tools,
    toolsLoading,
    toolsError,
    selectedName,
    selectedTool,
    formValues,
    running,
    result,
    loadError,
    openToolPanel,
    closeToolPanel,
    selectTool,
    invokeTool,
    cancelInvoke,
    cleanup
  }
}
