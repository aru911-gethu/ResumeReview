import { useEffect, useState } from "react"
import { apiGet } from "@/lib/api"
import type { GraphItem } from "@/lib/types"
import { GraphList } from "./GraphPage"
import { Input } from "@/components/ui/input"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { toast } from "sonner"

interface Research {
  mission: string
  recent_news: string[]
  culture_notes: string[]
  talking_points: string[]
}

export function UpskillPage() {
  const [data, setData] = useState<{ gaps: GraphItem[]; learn_next: GraphItem[] } | null>(null)
  const [company, setCompany] = useState("")
  const [research, setResearch] = useState<Research | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    void apiGet<{ gaps: GraphItem[]; learn_next: GraphItem[] }>("/api/upskill").then(setData)
  }, [])

  async function doResearch() {
    if (!company.trim()) return
    setBusy(true)
    try {
      setResearch(await apiGet<Research>(`/api/companies/${encodeURIComponent(company)}/research`))
    } catch (err) {
      toast.error(String(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold tracking-tight">Upskill</h1>
      {data && <GraphList title="Gaps" items={data.gaps} />}
      {data && <GraphList title="Learn next" items={data.learn_next} />}

      <section className="space-y-2">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">Company research</h2>
        <div className="flex gap-2">
          <Input placeholder="Company name" value={company} onChange={(e) => setCompany(e.target.value)} />
          <Button onClick={() => void doResearch()} disabled={busy}>
            {busy ? "…" : "Research"}
          </Button>
        </div>
        {research && (
          <Card className="space-y-2 p-4 text-sm">
            <p>{research.mission}</p>
            {research.talking_points?.length > 0 && (
              <div>
                <div className="font-semibold">Talking points</div>
                <ul className="list-inside list-disc text-muted-foreground">
                  {research.talking_points.map((t, i) => (
                    <li key={i}>{t}</li>
                  ))}
                </ul>
              </div>
            )}
          </Card>
        )}
      </section>
    </div>
  )
}
