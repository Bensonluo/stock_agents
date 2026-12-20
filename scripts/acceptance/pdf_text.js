ObjC.import('PDFKit');
ObjC.import('Foundation');
function run(argv) {
  const doc = $.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath(argv[0]));
  const n = doc.pageCount;
  const pages = [];
  for (let i = 0; i < n; i++) pages.push(ObjC.unwrap(doc.pageAtIndex(i).string));
  return JSON.stringify({ pages: n, texts: pages });
}
