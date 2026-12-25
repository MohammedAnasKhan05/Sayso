import type { ReactNode } from 'react'

interface SkeletonHandoffProps {
  loading: boolean
  children: ReactNode
}

/**
 * Interactive Effect E: Skeleton handoff.
 * Renders warm editorial shimmer placeholders while loading, then smoothly
 * reveals the real content without an abrupt layout flash.
 */
export function SkeletonHandoff({ loading, children }: SkeletonHandoffProps) {
  if (loading) {
    return (
      <div className="space-y-6" aria-busy="true" aria-label="Loading Sayso">
        <div className="surface-paper p-8">
          <div className="skeleton-shimmer h-4 w-32 rounded-full" />
          <div className="skeleton-shimmer mt-4 h-10 w-3/4 max-w-xl rounded-panel" />
          <div className="skeleton-shimmer mt-3 h-4 w-2/3 max-w-md rounded-full" />
        </div>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          {[0, 1, 2].map((i) => (
            <div key={i} className="surface-paper p-6">
              <div className="skeleton-shimmer h-3 w-20 rounded-full" />
              <div className="skeleton-shimmer mt-4 h-9 w-16 rounded-control" />
            </div>
          ))}
        </div>
        <div className="surface-paper space-y-3 p-6">
          {[0, 1, 2].map((i) => (
            <div key={i} className="skeleton-shimmer h-14 w-full rounded-control" />
          ))}
        </div>
      </div>
    )
  }

  return <div className="animate-fade-in-up">{children}</div>
}
