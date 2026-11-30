import { useEffect, useMemo, useRef, useState } from "react"
import { sha256, splitLines, lineRangeFromSelection, validatedLineRange } from "@/lib/source"
import { Btn, Notice } from "@/components/workspace/ui"

export interface SpanRef {
  start: number
  end: number
}

export function SourceView({
  text,
  expectedHash,
  highlight,
  onSelectRange,
  label,
}: {
  text: string
  expectedHash?: string
  highlight?: SpanRef
  onSelectRange?: (range: SpanRef) => void
  label: string
}) {
  const lines = useMemo(() => splitLines(text), [text])
  const [digest, setDigest] = useState<{ text: string; hash: string | null } | null>(null)
  const actual = digest?.text === text ? digest.hash : undefined
  const box = useRef<HTMLDivElement>(null)
  const [manualStart, setManualStart] = useState("")
  const [manualEnd, setManualEnd] = useState("")
  const [rangeError, setRangeError] = useState("")

  useEffect(() => {
    let live = true
    void sha256(text).then((hash) => live && setDigest({ text, hash }))
    return () => {
      live = false
    }
  }, [text])

  useEffect(() => {
    if (!highlight || !box.current) return
    box.current.querySelector<HTMLElement>(`[data-line="${highlight.start}"]`)?.scrollIntoView({ block: "center" })
  }, [highlight])

  const outOfRange = highlight && (highlight.start < 1 || highlight.end > lines.length || highlight.end < highlight.start)
  const mismatch = expectedHash && actual && expectedHash.toLowerCase() !== actual
  const verified = !expectedHash || (!!actual && !mismatch)
  const canPick = !!onSelectRange && verified

  function capture() {
    if (!canPick || !box.current) return
    const r = lineRangeFromSelection(box.current)
    if (r) onSelectRange?.({ start: r[0], end: r[1] })
  }

  function chooseRange() {
    if (!canPick) return
    const range = validatedLineRange(manualStart, manualEnd, lines.length)
    if (!range) {
      setRangeError(`Choose whole lines from 1 to ${lines.length}, with the end at or after the start.`)
      return
    }
    setRangeError("")
    onSelectRange?.({ start: range[0], end: range[1] })
  }

  function enterRange(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key !== "Enter") return
    e.preventDefault()
    chooseRange()
  }

  return (
    <figure className="ws-source">
      <figcaption className="ws-source-cap">
        <span>{label}</span>
        <span className="ws-mono">
          {lines.length} lines · sha256 {actual ? actual.slice(0, 12) : actual === null ? "unavailable in this browser" : "…"}
        </span>
      </figcaption>
      {!expectedHash && <p className="ws-hint">The service did not report a stored hash for this source, so integrity cannot be confirmed here.</p>}
      {mismatch && (
        <Notice tone="warn" title="Source differs from the stored version">
          Stored sha256 {expectedHash.slice(0, 12)} does not match the text shown. Treat cited spans as unverified.
        </Notice>
      )}
      {outOfRange && (
        <Notice tone="warn" title="Cited span is outside this source">
          Lines {highlight.start}–{highlight.end} do not exist in this {lines.length}-line version.
        </Notice>
      )}
      {onSelectRange && (
        <div className="ws-row ws-line-range" role="group" aria-label={`${label} line range selector`}>
          <label className="ws-label">Start line <input className="ws-input ws-input--inline" type="number" inputMode="numeric" min={1} max={lines.length} step={1} value={manualStart} onChange={(e) => { setManualStart(e.target.value); setRangeError("") }} onKeyDown={enterRange} disabled={!canPick} /></label>
          <label className="ws-label">End line <input className="ws-input ws-input--inline" type="number" inputMode="numeric" min={1} max={lines.length} step={1} value={manualEnd} onChange={(e) => { setManualEnd(e.target.value); setRangeError("") }} onKeyDown={enterRange} disabled={!canPick} /></label>
          <Btn type="button" variant="quiet" onClick={chooseRange} disabled={!canPick || !manualStart || !manualEnd}>Select cited lines</Btn>
          {rangeError && <p className="ws-hint" role="alert">{rangeError}</p>}
          {!verified && <p className="ws-hint">Line selection is unavailable until the stored source hash matches the text shown.</p>}
        </div>
      )}
      <div
        ref={box}
        className="ws-source-body"
        tabIndex={0}
        role="region"
        aria-label={`${label} text with line numbers`}
        onMouseUp={capture}
        onKeyUp={(e) => e.shiftKey && capture()}
      >
        {lines.map((line, i) => {
          const n = i + 1
          const on = highlight && n >= highlight.start && n <= highlight.end
          return (
            <div key={n} data-line={n} className={on ? "ws-line ws-line--on" : "ws-line"}>
              <span className="ws-ln" aria-hidden="true">
                {n}
              </span>
              <span className="ws-lt">{line || " "}</span>
            </div>
          )
        })}
      </div>
      {highlight && !outOfRange && (
        <p className="ws-hint">
          Highlighted lines {highlight.start}–{highlight.end} (1-based, inclusive).
        </p>
      )}
    </figure>
  )
}
