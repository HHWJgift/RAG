<template>
  <div v-if="searchVisible" class="modal-mask" @click.self="closeSearch">
    <div class="modal-box" ref="boxRef" role="dialog" aria-modal="true" aria-labelledby="search-modal-title" tabindex="-1">
      <div class="modal-head" id="search-modal-title">🔎 搜索文档</div>
      <div class="modal-body">
        <input
          v-model="searchKey"
          placeholder="输入文档名称搜索"
          class="search-input"
          aria-label="输入文档名称搜索"
          @keyup.enter="doSearch"
        />
      </div>
      <div class="modal-foot">
        <button class="btn-cancel" @click="closeSearch">取消</button>
        <button class="btn-primary" @click="doSearch">搜索</button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useKnowledge } from '../composables/useKnowledgeBase'
import { useFocusTrap } from '../composables/useFocusTrap'

const { searchVisible, searchKey, closeSearch, doSearch } = useKnowledge()
const boxRef = ref(null)
useFocusTrap(searchVisible, boxRef)
</script>

<style scoped>
.modal-mask {
  position: fixed;
  inset: 0;
  background: rgba(15, 23, 42, 0.45);
  backdrop-filter: blur(2px);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 100;
}
.modal-box {
  width: 360px;
  background: #fff;
  border-radius: 18px;
  overflow: hidden;
  box-shadow: 0 20px 50px rgba(15, 23, 42, 0.2);
}
.modal-head {
  padding: 18px 20px;
  font-weight: 600;
  font-size: 16px;
  display: flex;
  align-items: center;
  gap: 8px;
  border-bottom: 1px solid #eef1f6;
}
.modal-body {
  padding: 20px;
  font-size: 14px;
  color: #334155;
  line-height: 1.7;
}
.search-input {
  width: 100%;
  padding: 11px 14px;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  font-size: 14px;
  outline: none;
  transition: border-color 0.2s;
}
.search-input:focus {
  border-color: #2563eb;
}
.modal-foot {
  padding: 16px 20px;
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  border-top: 1px solid #eef1f6;
}
.btn-cancel {
  padding: 9px 18px;
  border: 1px solid #e2e8f0;
  background: #fff;
  border-radius: 10px;
  cursor: pointer;
  font-size: 14px;
}
.btn-primary {
  padding: 9px 18px;
  border: none;
  background: linear-gradient(135deg, #2563eb, #3b82f6);
  color: #fff;
  border-radius: 10px;
  cursor: pointer;
  font-size: 14px;
  transition: opacity 0.2s;
}
.btn-primary:hover {
  opacity: 0.9;
}
</style>
