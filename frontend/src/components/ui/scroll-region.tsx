import * as React from 'react';
import { useEffect, useRef, useState } from 'react';
import { cn } from '@/lib/utils';

/** What a scroll region still hides: nothing, the columns to its right, to its left, or both. */
type More = 'none' | 'right' | 'left' | 'both';

/**
 * A region that scrolls sideways under a wide table, saying in words when
 * columns are still out of sight: without the word a wide table reads as cut
 * off. The wrapper directly parents what it scrolls.
 */
export function ScrollRegion({
  children,
  className,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) {
  const scroller = useRef<HTMLDivElement>(null);
  const [more, setMore] = useState<More>('none');

  useEffect(() => {
    const element = scroller.current;
    if (!element) return;
    const read = () => {
      const ahead =
        element.scrollWidth - element.clientWidth - element.scrollLeft > 1;
      const behind = element.scrollLeft > 1;
      setMore(
        ahead && behind ? 'both' : ahead ? 'right' : behind ? 'left' : 'none',
      );
    };
    read();
    element.addEventListener('scroll', read, { passive: true });
    const observer =
      typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(read);
    observer?.observe(element);
    return () => {
      element.removeEventListener('scroll', read);
      observer?.disconnect();
    };
  }, []);

  return (
    <div className="min-w-0 space-y-2">
      <div
        {...props}
        ref={scroller}
        className={cn('max-w-full overflow-x-auto', className)}
        data-more={more}
      >
        {children}
      </div>
      {more !== 'none' && (
        <p className="text-xs text-muted-foreground print:hidden" aria-hidden>
          {more === 'left'
            ? '已到最右，向右滑动可回到前面的列'
            : more === 'both'
              ? '左右都还有列，可滑动查看'
              : '右边还有列，可向左滑动查看'}
        </p>
      )}
    </div>
  );
}
