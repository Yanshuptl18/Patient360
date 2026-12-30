import React from 'react';

interface SkeletonProps {
  className?: string;
}

export const Skeleton: React.FC<SkeletonProps> = ({ className = '' }) => (
  <div
    aria-hidden="true"
    className={`animate-pulse rounded-lg bg-slate-200/75 ${className}`}
  />
);

export const ListSkeleton: React.FC<{ rows?: number }> = ({ rows = 4 }) => (
  <div className="space-y-2.5" role="status" aria-label="Loading records">
    {Array.from({ length: rows }).map((_, i) => (
      <div key={i} className="p-3.5 rounded-xl border border-slate-200 bg-white space-y-2">
        <div className="flex items-center justify-between gap-2">
          <Skeleton className="h-3.5 w-2/5" />
          <Skeleton className="h-4 w-16 rounded-full" />
        </div>
        <Skeleton className="h-3 w-3/5" />
        <Skeleton className="h-3 w-1/3" />
      </div>
    ))}
    <span className="sr-only">Loading content...</span>
  </div>
);

export const CardGridSkeleton: React.FC<{ cards?: number }> = ({ cards = 4 }) => (
  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4" role="status" aria-label="Loading status cards">
    {Array.from({ length: cards }).map((_, i) => (
      <div key={i} className="p-4 rounded-xl border border-slate-200 bg-slate-50 space-y-3">
        <div className="flex items-center justify-between">
          <Skeleton className="h-8 w-8 rounded-lg" />
          <Skeleton className="h-5 w-20 rounded-full" />
        </div>
        <Skeleton className="h-4 w-28" />
        <Skeleton className="h-3 w-36" />
      </div>
    ))}
    <span className="sr-only">Loading...</span>
  </div>
);
