export function shouldShowScrollToLatest(
  { scrollHeight, scrollTop, clientHeight }: Pick<HTMLElement, 'scrollHeight' | 'scrollTop' | 'clientHeight'>,
  followsLatest: boolean,
  visible: boolean,
) {
  if (followsLatest || scrollHeight <= clientHeight + 1) return false
  const distance = scrollHeight - scrollTop - clientHeight
  return distance > 160 || (distance >= 48 && visible)
}
