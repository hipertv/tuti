import { useEffect, useRef, useState } from 'react'

/**
 * Anima um número subindo do valor anterior até o novo valor (easing cúbico).
 * Com "prefers-reduced-motion: reduce", retorna o valor final imediatamente.
 */
export function useAnimatedNumber(value: number, duration = 800): number {
  const [display, setDisplay] = useState(value)
  const prevRef = useRef(value)

  useEffect(() => {
    const reduce =
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches

    if (reduce) {
      prevRef.current = value
      setDisplay(value)
      return
    }

    const from = prevRef.current
    const to = value
    if (from === to) return

    let raf = 0
    const start = performance.now()

    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / duration)
      const eased = 1 - Math.pow(1 - t, 3)
      const current = from + (to - from) * eased
      setDisplay(current)
      if (t < 1) {
        raf = requestAnimationFrame(tick)
      } else {
        prevRef.current = to
      }
    }

    raf = requestAnimationFrame(tick)
    return () => {
      cancelAnimationFrame(raf)
      prevRef.current = to
    }
  }, [value, duration])

  return display
}
