import { useEffect, useState } from "react"
import { apiGet, apiPost } from "@/lib/api"
import type { Job, Unit, RefineResult } from "@/lib/types"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { Card } from "@/components/ui/card"
import { Separator } from "@/components/ui/separator"
import { toast } from "sonner"

function covered(job: Job, n: number): boolean {
  return (job.answers?.requirements || []).some((a) => a.n === n && a.covered)
}

function Units({ units }: { units: Unit[] }) {
  if (!units.length) return null
  return (
    <div className="space-y-3">
      {units.map((u) => (
        <Card key={u.id} className="border-l-4 border-l-primary p-4">
          <div className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{u.label}</div>
          <p className="mt-1">{u.text}</p>
          <div className="mt-1 text-xs text-muted-foreground">
            {u.serves?.length ? `serves: ${u.serves.join(", ")}` : "serves: none"}
          </div>
          {u.unverified?.length > 0 && (
            <div className="mt-2 rounded-md border border-amber-500/40 bg-amber-500/10 px-2.5 py-1.5 text-sm font-medium text-amber-700 dark:text-amber-300">
              UNVERIFIED: {u.unverified.join("; ")}
            </div>
          )}
        </Card>
      ))}
    </div>
  )
}

export function JobPage({ id }: { id: number }) {
  const [job, setJob] = useState<Job | null>(null)
  const [units, setUnits] = useState<Unit[]>([])
  const [request, setRequest] = useState("")
  const [reply, setReply] = useState("")
  const [history, setHistory] = useState<{ role: string; content: string }[]>([])
  const [echo, setEcho] = useState<string[] | null>(null)
  const [busy, setBusy] = useState<string | null>(null)

  async function load() {
    const j = await apiGet<Job>(`/api/jobs/${id}`)
    setJob(j)
    setUnits(j.units || [])
  }
  useEffect(() => {
    void load()
  }, [id])

  if (!job) return <p className="text-sm text-muted-foreground">Loading…</p>

  async function run(name: string, fn: () => Promise<void>) {
    setBusy(name)
    try {
      await fn()
    } catch (err) {
      toast.error(String(err))
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="space-y-6">
      <a href="#jobs" className="text-sm font-semibold text-primary">
        ← back to jobs
      </a>
      <div>
        <h1 className="text-2xl font-bold tracking-tight">{job.title || "Untitled"}</h1>
        <p className="text-sm text-muted-foreground">{job.company}</p>
        <span className="mt-2 inline-block rounded-full bg-primary/10 px-3 py-1 text-sm font-bold text-primary">
          Fit: {job.fit}%
        </span>
      </div>

      <section className="space-y-2">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">Requirements</h2>
        <div className="grid gap-1.5">
          {job.requirements.map((r) => (
            <Card key={r.n} className="flex items-start gap-2 p-2.5 text-sm">
              <span
                className={
                  "mt-1 h-2.5 w-2.5 flex-none rounded-full " +
                  (covered(job, r.n) ? "bg-emerald-500" : "bg-rose-500")
                }
              />
              <span>
                {r.n}. <span className="text-muted-foreground">[{r.kind}]</span> {r.text}
              </span>
            </Card>
          ))}
        </div>
      </section>

      <div className="flex flex-wrap gap-2">
        <Button
          disabled={busy !== null}
          onClick={() =>
            void run("tailor", async () => {
              const u = await apiPost<Unit[]>(`/api/jobs/${id}/tailor`)
              setUnits(u)
              toast.success("Tailored")
            })
          }
        >
          {busy === "tailor" ? "Tailoring…" : "Tailor"}
        </Button>
        <Button variant="outline" disabled aria-describedby="legacy-finalize-note" title="Legacy finalize is disabled">
          Finalize .docx (disabled)
        </Button>
        <span id="legacy-finalize-note" className="self-center text-xs text-muted-foreground">
          Legacy finalize is not the release path. Release validated PDFs from Resume Studio.
        </span>
        <Button
          variant="outline"
          disabled={busy !== null}
          onClick={() =>
            void run("echo", async () => setEcho(await apiGet<string[]>(`/api/jobs/${id}/echo`)))
          }
        >
          Echo check
        </Button>
      </div>

      {echo && (
        <Card className="p-3 text-sm">
          <div className="mb-1 font-semibold">Echoed words</div>
          {echo.length ? echo.join(", ") : "(none)"}
        </Card>
      )}

      {units.length > 0 && (
        <section className="space-y-3">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">
            Tailored units
          </h2>
          <Units units={units} />
        </section>
      )}

      <Separator />

      <section className="space-y-3">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">
          Refine by chat
        </h2>
        <Textarea
          placeholder="Ask for a change (e.g. 'make the summary shorter and lead with AI')"
          value={request}
          onChange={(e) => setRequest(e.target.value)}
          className="min-h-20"
        />
        <Button
          disabled={busy !== null || !request.trim() || !units.length}
          onClick={() =>
            void run("refine", async () => {
              const res = await apiPost<RefineResult>(`/api/jobs/${id}/refine`, { request, history })
              setReply((res.declined ? "Declined: " : "") + res.reply)
              setHistory((h) => [
                ...h,
                { role: "user", content: request },
                { role: "assistant", content: res.reply },
              ])
              setUnits(res.units)
              setRequest("")
            })
          }
        >
          {busy === "refine" ? "Thinking…" : "Send"}
        </Button>
        {reply && <p className="text-sm italic text-muted-foreground">{reply}</p>}
      </section>
    </div>
  )
}
