import { useEffect, useState } from "react"
import { apiGet } from "@/lib/api"
import type { GraphData, GraphItem } from "@/lib/types"
import { Card } from "@/components/ui/card"

export function GraphList({ title, items }: { title: string; items: GraphItem[] }) {
  return (
    <section className="space-y-2">
      <h2 className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">{title}</h2>
      <div className="grid gap-1.5">
        {!items?.length && <p className="text-sm text-muted-foreground">(none)</p>}
        {items?.map((it, i) => (
          <Card key={i} className="flex items-center justify-between p-2.5 text-sm">
            <span className="font-medium">{it.skill}</span>
            <span className="text-muted-foreground">
              {Array.isArray(it.jobs) ? it.jobs.join(", ") : ""} · demand {it.demand}
            </span>
          </Card>
        ))}
      </div>
    </section>
  )
}

export function GraphPage() {
  const [data, setData] = useState<GraphData | null>(null)
  useEffect(() => {
    void apiGet<GraphData>("/api/graph").then(setData)
  }, [])
  if (!data) return <p className="text-sm text-muted-foreground">Loading…</p>
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold tracking-tight">Skills graph</h1>
      <GraphList title="Best at" items={data.best_at} />
      <GraphList title="Gaps" items={data.gaps} />
      <GraphList title="Learn next" items={data.learn_next} />
    </div>
  )
}
