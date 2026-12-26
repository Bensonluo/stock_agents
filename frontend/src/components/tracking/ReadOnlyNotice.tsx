import { Notice } from '@/components/ui/notice'

/** The reader's sentence stays visible; how to turn personal records on sits behind a disclosure. */
export function ReadOnlyNotice({ what }: { what: string }) {
  return (
    <Notice tone="info" role="status">
      <p>当前环境不保存个人记录：{what}，已有的研究报告不受影响。</p>
      <details className="mt-1 text-xs text-slate-600">
        <summary className="cursor-pointer">如何开启个人记录</summary>
        <p className="mt-1">单人本地试用时，可在部署配置（.env）里把 RESEARCH_WORKSPACE_MODE 设为 single 开启。</p>
      </details>
    </Notice>
  )
}
