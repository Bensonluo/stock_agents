import type { Components } from 'react-markdown'

// A markdown answer carries the heading levels its author wrote. The page
// already states the one heading of level 1, so an answer's headings sit one
// level under it and stop at 6.
function demote(level: number) {
  const Tag = (`h${Math.min(level + 1, 6)}` as 'h2')
  return function DemotedHeading(props: React.HTMLAttributes<HTMLHeadingElement>) {
    return <Tag {...props} />
  }
}

export const demotedHeadings: Components = {
  h1: demote(1),
  h2: demote(2),
  h3: demote(3),
  h4: demote(4),
  h5: demote(5),
}
