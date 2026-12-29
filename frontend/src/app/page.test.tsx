// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const nav = vi.hoisted(() => ({ query: '', replace: vi.fn(), push: vi.fn() }))
vi.mock('next/navigation', () => ({ useRouter: () => nav, useSearchParams: () => new URLSearchParams(nav.query) }))
import HomePage from './page'
import type { InboxItem, Workbench } from '@/lib/workbench-api'

const item = (n: number): InboxItem => ({ id: `${n}`, kind: 'review', status: 'open', rank: 1, group_key: `${n}`, watch_item_id: `watch-${n}`, market: 'CN', symbol: '600519', title: `待办 ${n}`, summary: '变化', occurred_at: '2026-01-01', visible_at: '2026-01-01', snoozed_until: null, affected_count: 1, check_id: null, review_id: null, conditions: [], data_problem: null, actions: [] })
const sample = (): Workbench => ({ workspace: { mode: 'single', writable: true }, empty: false, tracking: { count: 10, last_successful_check_at: '2026-01-01', checked: 8, total: 10 }, first_screen: { todos: Array.from({ length: 8 }, (_, i) => item(i)), data_problems: { count: 1, earliest: item(7) } }, recent: { reports: [{ thread_id: 'react-1', symbol: 'AAPL', action: 'hold', created_at: '2026-01-01' }], watch_items: [] }, examples: { questions: ['问题一', '问题二', '问题三'], fictional_example: { symbol: 'DEMO', title: '示例', note: '说明' } } })
function respond(value: unknown) { vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => value })) }
beforeEach(() => { window.history.replaceState(null, ''); nav.query = ''; nav.replace.mockReset(); nav.push.mockReset(); vi.unstubAllGlobals() })
describe('工作台', () => {
  it('shows examples for an empty workspace', async () => {
    respond({ ...sample(), empty: true })
    render(<HomePage />)
    expect(await screen.findByText('示例 · 说明')).toBeInTheDocument()
    const question = screen.getByRole('link', { name: '问题一' })
    expect(question).toHaveAttribute('href', `/research?q=${encodeURIComponent('问题一')}`)
  })
  it('shows partial coverage, three ordered todos, data problems and report links', async () => {
    respond(sample()); render(<HomePage />)
    expect(await screen.findByText('已检查 8/10，2 项待补查')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '待办 0' })).toHaveAttribute('href', '/watchlist/watch-0')
    expect(screen.queryByRole('link', { name: '待办 3' })).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: /AAPL/ })).toHaveAttribute('href', '/result?thread_id=react-1')
    expect(screen.getByText(/数据问题：1 项/)).toBeInTheDocument()
  })
  it('distinguishes no changes from an empty workspace', async () => {
    const data = sample(); data.first_screen.todos = []; data.first_screen.data_problems.count = 0; data.first_screen.data_problems.earliest = null; data.tracking.checked = 10
    respond(data); render(<HomePage />)
    expect(await screen.findByText('暂无待复查变化。')).toBeInTheDocument()
    expect(screen.getByText('已检查 10/10')).toBeInTheDocument()
  })
  it('links the empty research list to the research page', async () => {
    const data = sample(); data.recent.reports = []
    respond(data); render(<HomePage />)
    expect(await screen.findByText('暂无近期研究。')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: '去个股研究' })).toHaveAttribute('href', '/research')
  })
  it('hides personalized content in shared mode', async () => {
    const data = sample(); data.workspace = { mode: 'shared', writable: false }; respond(data); render(<HomePage />)
    expect(await screen.findByText(/当前环境不保存个人记录/)).toBeInTheDocument()
    expect(screen.queryByText('待办 0')).not.toBeInTheDocument()
    // The page opens on what a reader can do; what is closed is said under it.
    const research = screen.getByRole('heading', { name: '个股研究' })
    const notice = screen.getByText(/当前环境不保存个人记录/)
    expect(research.compareDocumentPosition(notice) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(screen.getByRole('heading', { level: 1 }).parentElement?.textContent).toContain('开始个股研究，回看报告')
  })
  it('keeps first-screen controls in keyboard order and forwards the entered code', async () => {
    respond(sample()); render(<HomePage />)
    await screen.findByText('已检查 8/10，2 项待补查')
    const controls = Array.from(document.querySelectorAll<HTMLElement>('a, input, button'))
    expect(controls.slice(0, 3).map(element => element.textContent)).toEqual(['待办 0', '待办 1', '待办 2'])
    expect(controls[3]).toHaveTextContent('查看全部待办')
    const input = screen.getByLabelText('股票代码')
    input.focus()
    expect(input).toHaveFocus()
    fireEvent.change(input, { target: { value: '600519' } })
    fireEvent.click(screen.getByRole('button', { name: '填写研究问题' }))
    expect(nav.push).toHaveBeenCalledWith('/research?symbols=600519')
  })
  it('keeps leading zeros and the question even if the workbench is offline', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')))
    render(<HomePage />)
    expect(await screen.findByRole('alert')).toHaveTextContent('工作台加载失败')
    expect(screen.getByRole('link', {name:'体验一次财报复查'})).toHaveAttribute('href', '/demo/research')
    fireEvent.change(screen.getByLabelText('股票代码'), { target: {value: '600519、00700'} })
    const link = screen.getByRole('link', {name:'收入增长来自哪里？'})
    expect(decodeURIComponent(link.getAttribute('href')!)).toBe('/research?q=收入增长来自哪里？&symbols=600519、00700')
  })
  it('forwards legacy symbols and other parameters without running research', async () => {
    nav.query = 'symbols=600519&foo=bar'; render(<HomePage />)
    await waitFor(() => expect(nav.replace).toHaveBeenCalledWith('/research?symbols=600519&foo=bar'))
  })
})
