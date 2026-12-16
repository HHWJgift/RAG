<template>
  <div v-if="deleteConfirmVisible" class="modal-mask" @click.self="deleteConfirmVisible = false">
    <div class="modal-box" ref="boxRef" role="dialog" aria-modal="true" aria-labelledby="delete-modal-title" tabindex="-1">
      <div class="modal-head" id="delete-modal-title">
        <span class="modal-icon">⚠️</span>
        确认删除
      </div>
      <div class="modal-body">
        <p>确定要删除文档「{{ toDeleteDoc.name }}」？</p>
        <p class="modal-warn">删除会同时清除知识库向量，不可恢复。</p>
      </div>
      <div class="modal-foot">
        <button class="btn-cancel" @click="deleteConfirmVisible = false">取消</button>
        <button class="btn-del" @click="doDelete">确认删除</button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useKnowledge } from '../composables/useKnowledgeBase'
import { useFocusTrap } from '../composables/useFocusTrap'

const { deleteConfirmVisible, toDeleteDoc, doDelete } = useKnowledge()
const boxRef = ref(null)
useFocusTrap(deleteConfirmVisible, boxRef)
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
.modal-icon {
  display: inline-block;
  font-size: 16px;
  transform: scale(0.82);
}
.modal-body {
  padding: 20px;
  font-size: 14px;
  color: #334155;
  line-height: 1.7;
}
.modal-warn {
  margin-top: 6px;
  color: #dc2626;
  font-size: 13px;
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
.btn-del {
  padding: 9px 18px;
  border: none;
  background: #dc2626;
  color: #fff;
  border-radius: 10px;
  cursor: pointer;
  font-size: 14px;
}
</style>
