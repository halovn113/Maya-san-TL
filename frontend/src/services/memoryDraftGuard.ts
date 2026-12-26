const drafts = new Set<symbol>()
export function registerMemoryDraft(key: symbol, dirty: boolean) {
  if (dirty) drafts.add(key)
  else drafts.delete(key)
}
export function confirmDiscardMemoryDrafts(): boolean {
  return drafts.size === 0 || window.confirm('Có nội dung bộ nhớ chưa lưu. Bỏ thay đổi và tiếp tục?')
}
if (typeof window !== 'undefined') window.addEventListener('beforeunload', event => {
  if (drafts.size) { event.preventDefault(); event.returnValue = '' }
})
