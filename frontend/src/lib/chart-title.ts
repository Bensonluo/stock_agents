// The titles a chart composes around its own numbers, stated in the language
// of the title a surface gives it: a title in Chinese reads its counts in
// Chinese, one in English keeps the wording the surface chose.
const IN_ENGLISH = /^[A-Za-z]/

/** A rolling chart's title with the length of its window beside it. */
export function chartTitleWithWindow(title: string, windowBars: number): string {
  return IN_ENGLISH.test(title) ? `${title} (${windowBars} bars)` : `${title}(${windowBars} 根 bar)`
}

/** The line an Omega curve of a single point states in place of a chart. */
export function omegaPointLine(title: string, omega: number): string {
  const reading = omega.toFixed(2)
  return IN_ENGLISH.test(title)
    ? `${title}: Omega ${reading}x at a 0% threshold; no bar clears a higher one.`
    : `${title}:0% 门槛处的 Omega 为 ${reading}x,没有哪根 bar 越过更高的门槛。`
}
