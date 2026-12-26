// @vitest-environment jsdom
import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { Table, TBody, TD, TH, THead, TR } from './table';

function wide(
  scroller: Element,
  {
    client,
    scroll,
    left = 0,
  }: { client: number; scroll: number; left?: number },
) {
  Object.defineProperty(scroller, 'clientWidth', {
    value: client,
    configurable: true,
  });
  Object.defineProperty(scroller, 'scrollWidth', {
    value: scroll,
    configurable: true,
  });
  scroller.scrollLeft = left;
}

const rows = (
  <>
    <THead>
      <TR>
        <TH>股票</TH>
        <TH>权重</TH>
      </TR>
    </THead>
    <TBody>
      <TR>
        <TD>600519</TD>
        <TD>12%</TD>
      </TR>
    </TBody>
  </>
);

describe('Table', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('keeps the table in its own scroll region, the wrapper directly parenting it', () => {
    const { container } = render(<Table>{rows}</Table>);
    const table = screen.getByRole('table');
    expect(table.parentElement).toHaveClass('overflow-x-auto');
    expect(table.parentElement?.parentElement).toBe(container.firstChild);
  });

  it('says columns are out of sight to the right, and stops at the end', () => {
    const { container } = render(<Table>{rows}</Table>);
    const scroller = screen.getByRole('table').parentElement as HTMLElement;
    const read = () => fireEvent.scroll(scroller);

    wide(scroller, { client: 300, scroll: 640 });
    read();
    expect(container.textContent).toContain('右边还有列,可向左滑动查看');

    wide(scroller, { client: 300, scroll: 640, left: 340 });
    read();
    expect(container.textContent).toContain('已到最右,向右滑动可回到前面的列');
    expect(container.textContent).not.toContain('右边还有列');

    wide(scroller, { client: 300, scroll: 300, left: 0 });
    read();
    expect(container.textContent).not.toContain('滑动');
  });

  it('says nothing when the table fits or reads nothing until it is scrolled', () => {
    vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(640);
    vi.spyOn(HTMLElement.prototype, 'scrollWidth', 'get').mockReturnValue(640);
    const { container } = render(<Table>{rows}</Table>);
    expect(container.textContent).toBe('股票权重60051912%');
  });
});
