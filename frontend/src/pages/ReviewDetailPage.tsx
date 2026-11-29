import { useEffect, useMemo, useState } from "react"
import { apiGet, apiPost } from "@/lib/api"
import type { ReviewDoc, ReviewItem } from "@/lib/types"
import { Card } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { Input } from "@/components/ui/input"
import { ResumeDoc } from "@/components/ResumeDoc"
import { toast } from "sonner"

// [[ ]] mark changed spans; {n} is a placeholder for a number the user supplies.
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

type Choice = string // 'b' | 'a' | '0'.. | 'skip' | 'custom'

function defaultChoice(item: ReviewItem): Choice {
  if (item.find === null) return "skip"
  if (item.a && item.a !== item.b) return "a"
  return "b"
}

function rawChosen(item: ReviewItem, ch: Choice, custom: string | undefined, ai: string[]): string {
  if (ch === "custom") return custom ?? item.a ?? item.b
  if (ch === "a") return item.a
  if (ch === "b") return item.b
  if (ch === "skip") return ""
  if (ch.startsWith("ai-")) return ai[Number(ch.slice(3))] ?? item.b
  const idx = Number(ch)
  if (!Number.isNaN(idx) && item.alts && item.alts[idx]) return item.alts[idx].t
  return item.b
}

function chosenScore(item: ReviewItem, ch: Choice): number | null {
  if (ch === "a") return item.as
  if (ch === "b") return item.bs
  if (ch === "custom" || ch === "skip") return null
  const idx = Number(ch)
  if (!Number.isNaN(idx) && item.alts && item.alts[idx]) return item.alts[idx].s
  return item.bs
}

function buildPreview(
  base: string,
  items: ReviewItem[],
  choices: Record<number, Choice>,
  custom: Record<number, string>,
  aiAlts: Record<number, string[]>,
): string {
  let text = base
  items.forEach((item, i) => {
    const ch = choices[i] ?? defaultChoice(item)
    const ai = aiAlts[i] ?? []
    if (item.find) {
      if (ch !== "b") text = text.replace(item.find, clean(rawChosen(item, ch, custom[i], ai)))
    } else if (ch !== "skip" && rawChosen(item, ch, custom[i], ai)) {
      const addition = clean(rawChosen(item, ch, custom[i], ai))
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
        {score != null && <Badge variant="secondary" className="tabular-nums">{score.toFixed(1)}</Badge>}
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
  const [custom, setCustom] = useState<Record<number, string>>({})
  const [aiAlts, setAiAlts] = useState<Record<number, string[]>>({})
  const [answers, setAnswers] = useState<Record<number, string>>({})
  const [busyLine, setBusyLine] = useState<number | null>(null)
  const [openAlts, setOpenAlts] = useState<Record<number, boolean>>({})
  const [saving, setSaving] = useState(false)

  async function askAi(index: number, mode: "more" | "answer") {
    setBusyLine(index)
    try {
      const body =
        mode === "answer" ? { index, mode, answer: answers[index] || "" } : { index, mode }
      const res = await apiPost<{ versions: string[] }>(`/api/reviews/${id}/suggest`, body)
      if (!res.versions.length) {
        toast.error("No new version came back")
        return
      }
      setAiAlts((p) => {
        const existing = p[index] ?? []
        const merged = [...existing, ...res.versions]
        // auto-select the first new AI version so the preview updates immediately
        setChoices((c) => ({ ...c, [index]: `ai-${existing.length}` }))
        return { ...p, [index]: merged }
      })
      toast.success(mode === "answer" ? "Line fine-tuned" : "Added AI versions")
    } catch (err) {
      toast.error(String(err))
    } finally {
      setBusyLine(null)
    }
  }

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
    () => (doc ? buildPreview(doc.profile.base, doc.review.items, choices, custom, aiAlts) : ""),
    [doc, choices, custom, aiAlts],
  )

  // Live score estimate: before → cap as score-improving suggestions are accepted.
  const live = useMemo(() => {
    if (!doc) return { score: 0, pct: 0 }
    const { before, cap } = doc.review.meta
    if (before == null || cap == null) return { score: before ?? 0, pct: 0 }
    let potential = 0
    let achieved = 0
    doc.review.items.forEach((it, i) => {
      if (it.bs == null || it.as == null || it.as <= it.bs) return
      potential += it.as - it.bs
      const cs = chosenScore(it, choices[i] ?? defaultChoice(it))
      if (cs != null && cs > it.bs) achieved += cs - it.bs
    })
    const pct = potential > 0 ? Math.min(1, achieved / potential) : 0
    return { score: before + (cap - before) * pct, pct }
  }, [doc, choices])

  if (!doc) return <p className="text-sm text-muted-foreground">Loading…</p>
  const meta = doc.review.meta
  const accepted = doc.review.items.filter((it, i) => {
    const ch = choices[i] ?? defaultChoice(it)
    return it.find ? ch !== "b" : ch !== "skip"
  }).length

  async function save() {
    setSaving(true)
    try {
      await apiPost(`/api/reviews/${id}/decision`, { decisions: { choices, custom } })
      toast.success("Choices saved")
    } catch (err) {
      toast.error(String(err))
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="space-y-5">
      <a href="#reviews" className="text-sm font-semibold text-primary">← all reviews</a>

      {/* score header + live progress */}
      <div className="sticky top-14 z-10 rounded-xl border bg-background/95 p-4 backdrop-blur">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-extrabold tracking-tight">
              {doc.job.company} <span className="font-normal text-muted-foreground">· {doc.job.title}</span>
            </h1>
            <p className="text-sm text-muted-foreground">{accepted} of {doc.review.items.length} suggestions applied</p>
          </div>
          <div className="flex items-center gap-3">
            <div className="text-right">
              <div className="text-2xl font-extrabold tabular-nums text-primary">{live.score.toFixed(1)}</div>
              <div className="text-[10px] uppercase tracking-wide text-muted-foreground">est. score</div>
            </div>
            <Button size="sm" onClick={() => void save()} disabled={saving}>
              {saving ? "Saving…" : "Save"}
            </Button>
          </div>
        </div>
        {/* progress bar: before → cap */}
        <div className="mt-3">
          <div className="relative h-2 w-full rounded-full bg-muted">
            <div className="h-2 rounded-full bg-primary transition-all" style={{ width: `${live.pct * 100}%` }} />
          </div>
          <div className="mt-1 flex justify-between text-[11px] text-muted-foreground">
            <span>now {meta.before ?? "—"}</span>
            <span>ceiling {meta.cap ?? "—"}</span>
          </div>
        </div>
        {meta.ceiling && <p className="mt-2 text-xs leading-relaxed text-muted-foreground">{meta.ceiling}</p>}
      </div>

      {/* two-pane: choices | full-width résumé page */}
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_8.5in]">
        <div className="space-y-4">
          {doc.review.items.map((item, i) => {
            const ch = choices[i] ?? defaultChoice(item)
            const set = (c: Choice) => setChoices((p) => ({ ...p, [i]: c }))
            const isNew = item.find === null
            const extraAlts = (item.alts || []).filter((alt) => alt.t !== item.a)
            return (
              <Card key={i} className="space-y-2.5 p-4">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-semibold">{item.l}</span>
                  {item.serves?.map((n) => (
                    <Badge key={n} variant="outline" className="text-xs">req {n}</Badge>
                  ))}
                </div>
                {item.why && <p className="text-sm text-muted-foreground">{item.why}</p>}

                <div className="space-y-2">
                  {!isNew && (
                    <Option label="Keep current" score={item.bs} text={item.b} selected={ch === "b"} onClick={() => set("b")} />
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
                  {extraAlts.length > 0 &&
                    (openAlts[i] ? (
                      (item.alts || []).map((alt, ai) =>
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
                    ) : (
                      <button
                        type="button"
                        onClick={() => setOpenAlts((p) => ({ ...p, [i]: true }))}
                        className="text-xs font-semibold text-primary hover:underline"
                      >
                        + {extraAlts.length} alternative{extraAlts.length > 1 ? "s" : ""}
                      </button>
                    ))}

                  {/* AI-generated versions */}
                  {(aiAlts[i] ?? []).map((v, ai) => (
                    <Option
                      key={`ai-${ai}`}
                      label="AI version"
                      score={null}
                      text={v}
                      selected={ch === `ai-${ai}`}
                      onClick={() => set(`ai-${ai}`)}
                    />
                  ))}

                  {/* inline edit */}
                  {ch === "custom" && (
                    <Textarea
                      value={custom[i] ?? ""}
                      onChange={(e) => setCustom((p) => ({ ...p, [i]: e.target.value }))}
                      className="min-h-20 text-sm"
                    />
                  )}

                  <div className="flex flex-wrap items-center gap-3 pt-0.5">
                    {ch !== "custom" && !isNew && (
                      <button
                        type="button"
                        onClick={() => {
                          setCustom((p) => ({ ...p, [i]: clean(rawChosen(item, ch, custom[i], aiAlts[i] ?? [])) }))
                          set("custom")
                        }}
                        className="text-xs font-semibold text-muted-foreground hover:text-primary hover:underline"
                      >
                        ✎ edit myself
                      </button>
                    )}
                    <button
                      type="button"
                      disabled={busyLine === i}
                      onClick={() => void askAi(i, "more")}
                      className="text-xs font-semibold text-primary hover:underline disabled:opacity-50"
                    >
                      {busyLine === i ? "asking…" : "✦ ask AI for another version"}
                    </button>
                  </div>
                </div>

                {item.q && (
                  <div className="space-y-1.5 rounded-md bg-muted px-2.5 py-2">
                    <p className="text-xs text-muted-foreground">Fine-tune for the JD — {item.q}</p>
                    <div className="flex gap-2">
                      <Input
                        value={answers[i] ?? ""}
                        onChange={(e) => setAnswers((p) => ({ ...p, [i]: e.target.value }))}
                        placeholder="Your honest answer…"
                        className="h-8 text-sm"
                      />
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={busyLine === i || !(answers[i] || "").trim()}
                        onClick={() => void askAi(i, "answer")}
                      >
                        Apply
                      </Button>
                    </div>
                  </div>
                )}
              </Card>
            )
          })}
        </div>

        {/* right: full-width résumé page */}
        <div className="xl:sticky xl:top-44 xl:self-start">
          <div className="mb-2 flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Résumé preview</span>
            <Button size="sm" variant="outline" onClick={() => window.print()}>Save as PDF</Button>
          </div>
          <div className="max-h-[calc(100vh-13rem)] overflow-auto rounded-lg bg-muted/40 p-3">
            <ResumeDoc text={preview} />
          </div>
        </div>
      </div>
    </div>
  )
}
