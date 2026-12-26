import type { MetadataRoute } from 'next'

/**
 * Lets a reader add the workbench to a phone's home screen and open it without
 * the browser's own bars. The app is served under the `/stock` base path, which
 * a manifest's own URLs do not take on by themselves, so they state it.
 */
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: 'Stock Agent',
    short_name: 'Stock Agent',
    description: '个股研究、个股回测、选股策略与模拟盘的投研工作台。',
    lang: 'zh-CN',
    start_url: '/stock/',
    scope: '/stock/',
    display: 'standalone',
    background_color: '#ffffff',
    theme_color: '#2563eb',
    // The app file convention serves `icon1.png` (192 px) and `icon2.png`
    // (512 px) beside this file, and names a variant with one digit only. A
    // browser that asks for a raster icon (an install prompt, a home screen)
    // reads the two PNG entries.
    icons: [
      { src: '/stock/icon1.png', sizes: '192x192', type: 'image/png', purpose: 'any' },
      { src: '/stock/icon2.png', sizes: '512x512', type: 'image/png', purpose: 'any' },
      { src: '/stock/icon.svg', sizes: 'any', type: 'image/svg+xml', purpose: 'any' },
    ],
  }
}
