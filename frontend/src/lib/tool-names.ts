type ToolNames = Record<string, string> | undefined

/** A tool's Chinese name as a result or a progress state names it; its key when they name none. */
export function toolLabel(tool: string, names: ToolNames): string {
  return names?.[tool] ?? tool
}
