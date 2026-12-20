import type { WalkForwardReproducibility, WalkForwardResponse } from '@/lib/quant-api'
import { notRetainedZh } from '@/lib/reproducibility-zh'

export function WalkForwardArchive({ archive, reproducibility }: { archive?: WalkForwardResponse['input_archive']; reproducibility?: WalkForwardReproducibility }) {
  if (!archive) return null
  if (archive.status !== 'ready' || !archive.base64) {
    return <p role="status" className="text-sm text-amber-700">{archive.status === 'too_large' ? '输入档案超过大小上限，未生成；本次检验结果不受影响。' : '输入档案生成失败，本次检验结果不受影响。'}</p>
  }
  const data = archive.base64
  return <div><p className="text-sm">可按归档重跑（受限）{reproducibility ? `；未保留：${notRetainedZh(reproducibility.not_retained)}` : ''}</p><button type="button" className="text-sm text-blue-700 underline" onClick={() => {
    const binary = atob(data)
    const bytes = new Uint8Array(binary.length)
    for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i)
    const url = URL.createObjectURL(new Blob([bytes], { type: 'application/zip' }))
    const link = document.createElement('a')
    link.href = url
    link.download = 'walk-forward-inputs.zip'
    link.click()
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
  }}>下载所显示结果的行情输入档案</button></div>
}
