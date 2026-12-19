import type { LucideIcon } from 'lucide-react'

type PageHeaderProps = {
  /** The product line the page belongs to, stated above the title. */
  eyebrow: string
  title: string
  description: string
  icon: LucideIcon
}

/** The one heading of level 1 on an inner page, with its line and a line of description. */
export function PageHeader({ eyebrow, title, description, icon: Icon }: PageHeaderProps) {
  return (
    <header className="flex items-start gap-4">
      <div className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br from-blue-600 to-indigo-600 shadow-lg shadow-blue-600/20">
        <Icon className="h-5 w-5 text-white" />
      </div>
      <div className="space-y-1.5 min-w-0">
        <p className="text-xs font-medium tracking-widest text-blue-700">{eyebrow}</p>
        <h1 className="text-2xl md:text-3xl font-bold tracking-tight">{title}</h1>
        <p className="text-sm text-muted-foreground max-w-3xl text-pretty">{description}</p>
      </div>
    </header>
  )
}
