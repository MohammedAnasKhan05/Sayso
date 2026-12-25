import { useEffect, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from 'react'

interface MagneticButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  children: ReactNode
  strength?: number
}

function prefersReducedOrTouch(): boolean {
  if (typeof window === 'undefined') return true
  const reduced =
    window.matchMedia('(prefers-reduced-motion: reduce)').matches ||
    document.documentElement.getAttribute('data-reduced-motion') === 'true'
  const coarse = window.matchMedia('(pointer: coarse)').matches
  return reduced || coarse
}

/**
 * Interactive Effect C: Magnetic button.
 * Subtly pulls the button toward the cursor with a slightly stronger pull on its label.
 * Automatically disabled on touch devices and when reduced motion is enabled.
 */
export function MagneticButton({
  children,
  className = '',
  strength = 0.2,
  disabled,
  onMouseMove,
  onMouseLeave,
  ...rest
}: MagneticButtonProps) {
  const ref = useRef<HTMLButtonElement | null>(null)
  const [offset, setOffset] = useState({ x: 0, y: 0 })
  const [enabled, setEnabled] = useState(true)

  useEffect(() => {
    setEnabled(!prefersReducedOrTouch())
  }, [])

  const handleMove = (e: React.MouseEvent<HTMLButtonElement>) => {
    if (enabled && !disabled && !prefersReducedOrTouch() && ref.current) {
      const rect = ref.current.getBoundingClientRect()
      const dx = e.clientX - (rect.left + rect.width / 2)
      const dy = e.clientY - (rect.top + rect.height / 2)
      const maxPull = 6
      setOffset({
        x: Math.max(-maxPull, Math.min(maxPull, dx * strength)),
        y: Math.max(-maxPull, Math.min(maxPull, dy * strength)),
      })
    }
    onMouseMove?.(e)
  }

  const handleLeave = (e: React.MouseEvent<HTMLButtonElement>) => {
    setOffset({ x: 0, y: 0 })
    onMouseLeave?.(e)
  }

  return (
    <button
      ref={ref}
      disabled={disabled}
      onMouseMove={handleMove}
      onMouseLeave={handleLeave}
      className={className}
      style={{
        transform: `translate3d(${offset.x}px, ${offset.y}px, 0)`,
        transition:
          offset.x === 0 && offset.y === 0
            ? 'transform 0.42s cubic-bezier(0.22, 1, 0.36, 1)'
            : 'transform 0.14s ease-out',
      }}
      {...rest}
    >
      <span
        className="inline-flex items-center justify-center gap-2"
        style={{
          transform: `translate3d(${offset.x * 0.45}px, ${offset.y * 0.45}px, 0)`,
          transition:
            offset.x === 0 && offset.y === 0
              ? 'transform 0.46s cubic-bezier(0.22, 1, 0.36, 1)'
              : 'transform 0.12s ease-out',
        }}
      >
        {children}
      </span>
    </button>
  )
}
