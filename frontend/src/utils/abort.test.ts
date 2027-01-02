import { describe, expect, it } from 'vitest'
import { isRequestAborted } from './abort'

describe('isRequestAborted', () => {
  it('识别 axios 取消：code === ERR_CANCELED', () => {
    expect(isRequestAborted({ code: 'ERR_CANCELED' })).toBe(true)
  })

  it('识别 fetch 取消：DOMException AbortError', () => {
    expect(isRequestAborted(new DOMException('Aborted', 'AbortError'))).toBe(
      true,
    )
  })

  it('普通错误 / 无关对象返回 false', () => {
    expect(isRequestAborted(new Error('network'))).toBe(false)
    expect(isRequestAborted({ code: 'ECONNABORTED' })).toBe(false)
    expect(isRequestAborted(null)).toBe(false)
    expect(isRequestAborted('cancel')).toBe(false)
  })
})
