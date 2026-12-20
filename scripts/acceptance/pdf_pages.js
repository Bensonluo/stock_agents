ObjC.import('PDFKit');
ObjC.import('AppKit');
function run(argv) {
  const doc = $.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath(argv[0]));
  const n = doc.pageCount;
  const out = [];
  for (let i = 0; i < n; i++) {
    const page = doc.pageAtIndex(i);
    const bounds = page.boundsForBox($.kPDFDisplayBoxMediaBox);
    const w = 760, h = Math.round(w * bounds.size.height / bounds.size.width);
    const img = page.thumbnailOfSizeForBox($.NSMakeSize(w * 2, h * 2), $.kPDFDisplayBoxMediaBox);
    const rep = $.NSBitmapImageRep.imageRepWithData(img.TIFFRepresentation);
    const png = rep.representationUsingTypeProperties($.NSBitmapImageFileTypePNG, $());
    const path = argv[1] + '/page-' + (i + 1) + '.png';
    png.writeToFileAtomically(path, true);
    out.push(path + ' ' + w + 'x' + h + ' pagepts=' + bounds.size.width + 'x' + bounds.size.height);
  }
  return out.join('\n');
}
