import { useEffect, useState } from "react"
import { apiGet, apiPost } from "@/lib/api"
import type { JobSummary } from "@/lib/types"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { Card } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { toast } from "sonner"

function fitTone(fit: number): string {
  if (fit >= 70) return "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400"
  if (fit >= 45) return "bg-amber-500/15 text-amber-600 dark:text-amber-400"
  return "bg-rose-500/15 text-rose-600 dark:text-rose-400"
}

export function JobsPage() {
  const [jobs, setJobs] = useState<JobSummary[]>([])
  const [jd, setJd] = useState("")
  const [title, setTitle] = useState("")
  const [company, setCompany] = useState("")
  const [busy, setBusy] = useState(false)

  async function load() {
    setJobs(await apiGet<JobSummary[]>("/api/jobs"))
  }
  useEffect(() => {
    void load()
  }, [])

  async function add() {
    if (!jd.trim()) {
      toast.error("Paste a job description first")
      return
    }
    setBusy(true)
    try {
      await apiPost("/api/jobs", { jd, title, company })
      setJd("")
      setTitle("")
      setCompany("")
      await load()
      toast.success("Job added and scored")
    } catch (err) {
      toast.error(String(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Jobs</h1>
        <p className="text-sm text-muted-foreground">
          Paste a job description to see your honest fit, then tailor your resume.
        </p>
      </div>

      <Card className="space-y-3 p-4">
        <Textarea
          placeholder="Paste the job description here…"
          value={jd}
          onChange={(e) => setJd(e.target.value)}
          className="min-h-32"
        />
        <div className="grid gap-3 sm:grid-cols-2">
          <Input placeholder="Title (optional)" value={title} onChange={(e) => setTitle(e.target.value)} />
          <Input placeholder="Company (optional)" value={company} onChange={(e) => setCompany(e.target.value)} />
        </div>
        <Button onClick={() => void add()} disabled={busy} className="w-fit">
          {busy ? "Scoring…" : "Add job"}
        </Button>
      </Card>

      <div className="grid gap-3">
        {jobs.length === 0 && <p className="text-sm text-muted-foreground">No jobs yet.</p>}
        {jobs.map((job) => (
          <a key={job.id} href={`#job/${job.id}`}>
            <Card className="flex items-center justify-between p-4 transition-colors hover:border-primary">
              <div>
                <div className="font-semibold">{job.title || "Untitled"}</div>
                <div className="text-sm text-muted-foreground">{job.company || "—"}</div>
              </div>
              <Badge className={fitTone(job.fit)} variant="secondary">
                {job.fit}% fit
              </Badge>
            </Card>
          </a>
        ))}
      </div>
    </div>
  )
}
