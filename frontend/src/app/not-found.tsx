import Link from 'next/link'
import { Compass, History, Home } from 'lucide-react'
import { DocumentTitle } from '@/components/layout/DocumentTitle'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'

// What a reader sees at an address the product has no page for: said in the
// reader's language, with the ways back to the workbench in reach.
export default function NotFound() {
  return (
    <div className="container mx-auto flex justify-center px-4 py-16">
      <DocumentTitle title="页面不存在" />
      <Card className="w-full max-w-md">
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Compass className="h-5 w-5 text-blue-600" aria-hidden />
            <h1 className="text-xl font-semibold">找不到这个页面</h1>
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="text-sm text-muted-foreground">
            地址可能输错了，或者这条记录已经不在。之前的分析可以从历史记录里重新打开。
          </p>
          <div className="flex flex-wrap gap-2">
            <Button asChild>
              <Link href="/">
                <Home className="mr-1 h-4 w-4" aria-hidden />
                返回工作台
              </Link>
            </Button>
            <Button variant="outline" asChild>
              <Link href="/history">
                <History className="mr-1 h-4 w-4" aria-hidden />
                查看历史记录
              </Link>
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  )
}
