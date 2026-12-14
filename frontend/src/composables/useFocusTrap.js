import { nextTick, watch, onUnmounted } from 'vue'

const FOCUSABLE =
  'button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"])'

/**
 * 弹窗焦点管理：打开时聚焦首个可聚焦元素，Tab/Shift+Tab 在弹窗内循环。
 * @param {import('vue').Ref<boolean>} visible 控制弹窗显隐的 ref
 * @param {import('vue').Ref<HTMLElement|null>} containerRef 弹窗根元素的 ref
 */
export function useFocusTrap(visible, containerRef) {
  let previouslyFocused = null

  watch(visible, async (open) => {
    if (open) {
      await nextTick()
      previouslyFocused = document.activeElement
      const el = containerRef.value
      const items = el ? [...el.querySelectorAll(FOCUSABLE)] : []
      ;(items[0] || el)?.focus?.()
    } else if (previouslyFocused) {
      // 关闭后把焦点还给原来触发弹窗的元素
      previouslyFocused.focus?.()
      previouslyFocused = null
    }
  })

  function onTrapKeydown(e) {
    if (!visible.value || e.key !== 'Tab') return
    const el = containerRef.value
    if (!el) return
    const items = [...el.querySelectorAll(FOCUSABLE)].filter((node) => node.offsetParent !== null)
    if (!items.length) return
    const first = items[0]
    const last = items[items.length - 1]
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault()
      last.focus()
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault()
      first.focus()
    }
  }

  // 在捕获阶段监听，确保先于弹窗内部处理
  document.addEventListener('keydown', onTrapKeydown, true)
  onUnmounted(() => document.removeEventListener('keydown', onTrapKeydown, true))
}
