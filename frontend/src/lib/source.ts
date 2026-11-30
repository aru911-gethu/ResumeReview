// Mirrors the server's split_lines so 1-based line numbers agree with stored spans.
export function splitLines(text: string): string[] {
  const lines = text.split(/\r\n|\n|\r/)
  if (lines.length > 1 && lines[lines.length - 1] === "") lines.pop()
  return lines
}

export function sliceLines(text: string, start: number, end: number): string {
  const lines = splitLines(text)
  if (start < 1 || end < start || end > lines.length) return ""
  return lines.slice(start - 1, end).join("\n")
}

export function validatedLineRange(startText: string, endText: string, count: number): [number, number] | null {
  if (!/^\d+$/.test(startText) || !/^\d+$/.test(endText)) return null
  const start = Number(startText)
  const end = Number(endText)
  return Number.isSafeInteger(start) && Number.isSafeInteger(end) && start >= 1 && end >= start && end <= count ? [start, end] : null
}

export async function sha256(text: string): Promise<string | null> {
  if (!globalThis.crypto?.subtle) return null
  const bytes = new TextEncoder().encode(text)
  const digest = await crypto.subtle.digest("SHA-256", bytes)
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("")
}

export function lineRangeFromSelection(container: HTMLElement): [number, number] | null {
  const sel = window.getSelection()
  if (!sel || sel.rangeCount === 0 || sel.isCollapsed) return null
  const range = sel.getRangeAt(0)
  const lineOf = (node: Node | null): number | null => {
    let el: Node | null = node
    while (el && el !== container) {
      if (el instanceof HTMLElement && el.dataset.line) return Number(el.dataset.line)
      el = el.parentNode
    }
    return null
  }
  const a = lineOf(range.startContainer)
  const b = lineOf(range.endContainer)
  if (a == null || b == null) return null
  return [Math.min(a, b), Math.max(a, b)]
}
