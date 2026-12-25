import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'

export interface GlideTabItem<T extends string> {
  id: T
  label: string
  badge?: number
}

interface TabPillGlideProps<T extends string> {
  items: GlideTabItem<T>[]
  activeId: T
  onChange: (id: T) => void
  size?: 'sm' | 'md'
  variant?: 'nav' | 'filter'
  ariaLabel?: string
}

/**
 * Interactive Effect D: Tab pill glide.
 * Active indicator glides fluidly between tabs — its leading edge moves first
 * and its trailing edge catches up with a slight delay for an elastic feel.
 */
export function TabPillGlide<T extends string>({
  items,
  activeId,
  onChange,
  size = 'md',
  variant = 'nav',
  ariaLabel = 'Section tabs',
}: TabPillGlideProps<T>) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const buttonRefs = useRef<Record<string, HTMLButtonElement | null>>({})
  const prevIndexRef = useRef<number>(items.findIndex((i) => i.id === activeId))

  const [pill, setPill] = useState<{ left: number; right: number; ready: boolean }>({
    left: 0,
    right: 0,
    ready: false,
  })
  const [direction, setDirection] = useState<'right' | 'left'>('right')

  const measure = useCallback(() => {
    const container = containerRef.current
    const activeEl = buttonRefs.current[activeId]
    if (!container || !activeEl) return
    const left = activeEl.offsetLeft
    const right = container.offsetWidth - (activeEl.offsetLeft + activeEl.offsetWidth)
    setPill({ left, right, ready: true })
  }, [activeId])

  useLayoutEffect(() => {
    const nextIdx = items.findIndex((i) => i.id === activeId)
    if (nextIdx !== prevIndexRef.current && prevIndexRef.current >= 0) {
      setDirection(nextIdx > prevIndexRef.current ? 'right' : 'left')
    }
    prevIndexRef.current = nextIdx
    measure()
  }, [activeId, items, measure])

  useEffect(() => {
    const observer = new ResizeObserver(measure)
    if (containerRef.current) observer.observe(containerRef.current)
    window.addEventListener('resize', measure)
    return () => {
      observer.disconnect()
      window.removeEventListener('resize', measure)
    }
  }, [measure])

  // Leading edge starts fast (175ms), trailing edge follows with delay (290ms + 55ms)
  const transitionStyle = !pill.ready
    ? 'none'
    : direction === 'right'
      ? 'right 180ms cubic-bezier(0.22, 1, 0.36, 1), left 290ms cubic-bezier(0.22, 1, 0.36, 1) 55ms'
      : 'left 180ms cubic-bezier(0.22, 1, 0.36, 1), right 290ms cubic-bezier(0.22, 1, 0.36, 1) 55ms'

  const pillSurface =
    variant === 'nav'
      ? 'bg-ink border border-ink'
      : 'bg-accent border border-ink'

  return (
    <div
      ref={containerRef}
      role="tablist"
      aria-label={ariaLabel}
      className={`relative inline-flex items-center rounded-full border border-muted bg-paper p-1 ${
        size === 'sm' ? 'gap-0.5' : 'gap-0.5'
      }`}
    >
      {pill.ready && (
        <span
          aria-hidden="true"
          className={`pointer-events-none absolute bottom-1 top-1 rounded-full ${pillSurface}`}
          style={{
            left: `${pill.left}px`,
            right: `${pill.right}px`,
            transition: transitionStyle,
          }}
        />
      )}
      {items.map((item) => {
        const isActive = item.id === activeId
        return (
          <button
            key={item.id}
            ref={(el) => {
              buttonRefs.current[item.id] = el
            }}
            role="tab"
            type="button"
            aria-selected={isActive}
            onClick={() => onChange(item.id)}
            className={`relative z-10 inline-flex items-center gap-1.5 whitespace-nowrap rounded-full font-semibold transition-colors duration-150 ${
              size === 'sm' ? 'px-3 py-1 text-xs' : 'px-3.5 py-1.5 text-xs'
            } ${
              isActive
                ? variant === 'nav'
                  ? 'text-cream'
                  : 'text-white'
                : 'text-espresso hover:text-ink'
            }`}
          >
            <span>{item.label}</span>
            {item.badge !== undefined && item.badge > 0 && (
              <span
                className={`rounded-full px-1.5 py-0.2 text-[10px] font-bold ${
                  isActive ? 'bg-paper/20 text-white' : 'bg-warm text-ink'
                }`}
              >
                {item.badge}
              </span>
            )}
          </button>
        )
      })}
    </div>
  )
}
