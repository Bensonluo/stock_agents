import * as React from 'react';
import { cn } from '@/lib/utils';

/** A grey pulse block standing in for content that is still loading. */
export function Skeleton({
  className,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      aria-hidden
      className={cn('animate-pulse rounded-md bg-slate-200/80', className)}
      {...props}
    />
  );
}

/**
 * The placeholder for a list page: the layout the loaded page will have, in
 * grey blocks, with a status line for assistive technology. A page whose
 * layout is known reads faster to a reader than a lone spinner.
 */
export function PageSkeleton({
  label = '加载中…',
  cards = 3,
  rows = 4,
  className,
}: {
  label?: string;
  cards?: number;
  rows?: number;
  className?: string;
}) {
  return (
    <div
      role="status"
      aria-live="polite"
      className={cn('min-w-0 space-y-6', className)}
    >
      <span className="sr-only">{label}</span>
      <div className="grid gap-4 sm:grid-cols-3">
        {Array.from({ length: cards }, (_, index) => (
          <div
            key={index}
            className="space-y-3 rounded-lg border border-slate-200/80 p-4 shadow-sm"
          >
            <Skeleton className="h-3 w-20" />
            <Skeleton className="h-5 w-28" />
          </div>
        ))}
      </div>
      <div className="space-y-3 rounded-lg border border-slate-200/80 p-5 shadow-sm">
        <Skeleton className="h-4 w-32" />
        <Skeleton className="h-3 w-64" />
        {Array.from({ length: rows }, (_, index) => (
          <Skeleton key={index} className="h-10 w-full" />
        ))}
      </div>
    </div>
  );
}
