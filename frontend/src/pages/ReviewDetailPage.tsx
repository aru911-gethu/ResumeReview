import { useEffect, useMemo, useState } from "react"
import { apiGet, apiPost } from "@/lib/api"
import type { ReviewDoc, ReviewItem } from "@/lib/types"
import { Card } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { ResumeDoc } from "@/components/ResumeDoc"
import { toast } from "sonner"

// --- text helpers ----------------------------------------------------------
// [[ ]] mark inserted/changed spans; {n} is a placeholder for a number the user supplies.
function clean(text: string): string {
  return text.replace(/\[\[|\]\]/g, "").replace(/\{n\}/g, "…")
}

function MarkedText({ text }: { text: string }) {
  const parts = text.split(/(\[\[.*?\]\])/gs)
  return (
    <>
      {parts.map((p, i) =>
        p.startsWith("[[") && p.endsWith("]]") ? (
          <mark key={i} className="rounded bg-primary/15 px-0.5 text-foreground">
            {p.slice(2, -2).replace(/\{n\}/g, "…")}
          </mark>
        ) : (
          <span key={i}>{p.replace(/\{n\}/g, "…")}</span>
        ),
      )}
    </>
  )
}

type Choice = string // 'b' | 'a' | '0'.. (alt index) | 'skip'

function defaultChoice(item: ReviewItem): Choice {
  if (item.find === null) return "skip" // new line: off by default
  if (item.a && item.a !== item.b) return "a" // default to the recommended rewrite
  return "b"
}

function chosenText(item: ReviewItem, ch: Choice): string {
  if (ch === "a") return item.a
  if (ch === "b") return item.b
  if (ch === "skip") return ""
  const idx = Number(ch)
  if (!Number.isNaN(idx) && item.alts && item.alts[idx]) return item.alts[idx].t
  return item.b
}

function buildPreview(base: string, items: ReviewItem[], choices: Record<number, Choice>): string {
  let text = base
  items.forEach((item, i) => {
    const ch = choices[i] ?? defaultChoice(item)
    if (item.find) {
      if (ch !== "b") {
        const replacement = clean(chosenText(item, ch))
        text = text.replace(item.find, replacement)
      }
    } else if (ch !== "skip" && item.a) {
      const addition = clean(chosenText(item, ch))
      if (item.after && text.includes(item.after)) {
        const at = text.indexOf(item.after)
        const eol = text.indexOf("\n", at)
        const cut = eol === -1 ? text.length : eol
        text = text.slice(0, cut) + "\n" + addition + text.slice(cut)
      } else {
        text = text + "\n" + addition
      }
    }
  })
  return text
}

// --- option row ------------------------------------------------------------
function Option({
  label,
  score,
  text,
  selected,
  onClick,
}: {
  label: string
  score: number | null
  text: string
  selected: boolean
  onClick: () => void
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={
        "w-full rounded-lg border p-3 text-left text-sm transition-colors " +
        (selected ? "border-primary bg-primary/5 ring-1 ring-primary" : "border-border hover:border-primary/50")
      }
    >
      <div className="mb-1 flex items-center justify-between gap-2">
        <span className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{label}</span>
        {score != null && (
          <Badge variant="secondary" className="tabular-nums">
            {score.toFixed(1)}
          </Badge>
        )}
      </div>
      <div className="leading-snug">
        <MarkedText text={text} />
      </div>
    </button>
  )
}

export function ReviewDetailPage({ id }: { id: string }) {
  const [doc, setDoc] = useState<ReviewDoc | null>(null)
  const [choices, setChoices] = useState<Record<number, Choice>>({})
  const [openAlts, setOpenAlts] = useState<Record<number, boolean>>({})
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    apiGet<ReviewDoc>(`/api/reviews/${id}`).then((d) => {
      setDoc(d)
      const init: Record<number, Choice> = {}
      d.review.items.forEach((it, i) => {
        init[i] = d.decisions?.choices?.[i] ?? defaultChoice(it)
      })
      setChoices(init)
    })
  }, [id])

  const preview = useMemo(
    () => (doc ? buildPreview(doc.profile.base, doc.review.items, choices) : ""),
    [doc, choices],
  )

  if (!doc) return <p className="text-sm text-muted-foreground">Loading…</p>
  const meta = doc.review.meta
  const accepted = doc.review.items.filter((it, i) => {
    const ch = choices[i] ?? defaultChoice(it)
    return it.find ? ch !== "b" : ch !== "skip"
  }).length

  async function save() {
    setSaving(true)
    try {
      await apiPost(`/api/reviews/${id}/decision`, { decisions: { choices } })
      toast.success("Choices saved")
    } catch (err) {
      toast.error(String(err))
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="space-y-5">
      <a href="#reviews" className="text-sm font-semibold text-primary">
        ← all reviews
      </a>

      {/* score header */}
      <div className="sticky top-14 z-10 rounded-xl border bg-background/90 p-4 backdrop-blur">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-extrabold tracking-tight">
              {doc.job.company} <span className="font-normal text-muted-foreground">· {doc.job.title}</span>
            </h1>
            <p className="text-sm text-muted-foreground">
              {accepted} of {doc.review.items.length} suggestions applied
            </p>
          </div>
          <div className="flex items-center gap-2 text-sm font-bold">
            <span className="rounded-full bg-muted px-3 py-1.5 text-muted-foreground">now {meta.before ?? "—"}</span>
            <span className="text-muted-foreground">→</span>
            <span className="rounded-full bg-primary/10 px-3 py-1.5 text-primary">ceiling {meta.cap ?? "—"}</span>
            <Button size="sm" onClick={() => void save()} disabled={saving}>
              {saving ? "Saving…" : "Save"}
            </Button>
          </div>
        </div>
        {meta.ceiling && <p className="mt-2 text-xs leading-relaxed text-muted-foreground">{meta.ceiling}</p>}
      </div>

      {/* two-pane */}
      <div className="grid gap-6 lg:grid-cols-[1.3fr_1fr]">
        {/* left: line-by-line choices */}
        <div className="space-y-4">
          {doc.review.items.map((item, i) => {
            const ch = choices[i] ?? defaultChoice(item)
            const set = (c: Choice) => setChoices((prev) => ({ ...prev, [i]: c }))
            const isNew = item.find === null
            return (
              <Card key={i} className="space-y-2.5 p-4">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-semibold">{item.l}</span>
                  {item.serves?.map((n) => (
                    <Badge key={n} variant="outline" className="text-xs">
                      req {n}
                    </Badge>
                  ))}
                </div>
                {item.why && <p className="text-sm text-muted-foreground">{item.why}</p>}

                <div className="space-y-2">
                  {!isNew && (
                    <Option
                      label="Keep current"
                      score={item.bs}
                      text={item.b}
                      selected={ch === "b"}
                      onClick={() => set("b")}
                    />
                  )}
                  {item.a && item.a !== item.b && (
                    <Option
                      label={isNew ? "Add this line" : "Recommended"}
                      score={item.as}
                      text={item.a}
                      selected={ch === "a"}
                      onClick={() => set("a")}
                    />
                  )}
                  {(() => {
                    const extraAlts = (item.alts || []).filter((alt) => alt.t !== item.a)
                    if (extraAlts.length === 0) return null
                    if (!openAlts[i]) {
                      return (
                        <button
                          type="button"
                          onClick={() => setOpenAlts((p) => ({ ...p, [i]: true }))}
                          className="text-xs font-semibold text-primary hover:underline"
                        >
                          + {extraAlts.length} alternative{extraAlts.length > 1 ? "s" : ""}
                        </button>
                      )
                    }
                    return (item.alts || []).map((alt, ai) =>
                      alt.t !== item.a ? (
                        <Option
                          key={ai}
                          label={`Alternative ${ai + 1}`}
                          score={alt.s}
                          text={alt.t}
                          selected={ch === String(ai)}
                          onClick={() => set(String(ai))}
                        />
                      ) : null,
                    )
                  })()}
                  {isNew && (
                    <Option label="Skip" score={null} text="Leave this off the résumé." selected={ch === "skip"} onClick={() => set("skip")} />
                  )}
                </div>

                {item.q && (
                  <p className="rounded-md bg-muted px-2.5 py-1.5 text-xs text-muted-foreground">
                    Raises the score if you can answer: {item.q}
                  </p>
                )}
              </Card>
            )
          })}
        </div>

        {/* right: live résumé preview (PDF-style) */}
        <div className="lg:sticky lg:top-44 lg:self-start" id="resume-pane">
          <div className="mb-2 flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
              Live preview
            </span>
            <Button size="sm" variant="outline" onClick={() => window.print()}>
              Save as PDF
            </Button>
          </div>
          <Card className="max-h-[calc(100vh-13rem)] overflow-auto p-0 shadow-md">
            <ResumeDoc text={preview} />
          </Card>
        </div>
      </div>
    </div>
  )
}
