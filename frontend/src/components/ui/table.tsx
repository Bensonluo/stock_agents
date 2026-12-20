import * as React from 'react'
import { cn } from '@/lib/utils'

/**
 * A table inside its own horizontal scroll region. Wide tables stay within the
 * page instead of stretching it, and the wrapper directly parents the table.
 */
export function Table({
  children,
  className,
  minWidth = 'min-w-[640px]',
}: {
  children: React.ReactNode
  className?: string
  minWidth?: string
}) {
  return (
    <div className={cn('max-w-full overflow-x-auto rounded-lg border border-slate-200 bg-white', className)}>
      <table className={cn('w-full border-collapse text-left text-sm tabular-nums', minWidth)}>{children}</table>
    </div>
  )
}

export function THead({ children }: { children: React.ReactNode }) {
  return <thead className="bg-slate-50 text-xs font-medium text-slate-500">{children}</thead>
}

export function TBody({ children }: { children: React.ReactNode }) {
  return <tbody className="divide-y divide-slate-100">{children}</tbody>
}

export function TR({
  children,
  className,
}: {
  children: React.ReactNode
  className?: string
}) {
  return <tr className={cn('align-top transition-colors hover:bg-slate-50/70', className)}>{children}</tr>
}

export function TH({
  children,
  className,
}: {
  children?: React.ReactNode
  className?: string
}) {
  return <th className={cn('whitespace-nowrap px-3 py-2.5 font-medium', className)}>{children}</th>
}

export function TD({
  children,
  className,
}: {
  children?: React.ReactNode
  className?: string
}) {
  return <td className={cn('px-3 py-2.5 align-top text-slate-700', className)}>{children}</td>
}
