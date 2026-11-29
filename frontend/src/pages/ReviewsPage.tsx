import { useEffect, useState } from "react"
import { apiGet } from "@/lib/api"
import type { ReviewSummary } from "@/lib/types"
import { Card } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"

function ScorePill({ before, cap }: { before: number | null; cap: number | null }) {
  return (
    <div className="flex items-center gap-1.5 text-sm font-semibold">
      <span className="rounded-full bg-muted px-2.5 py-1 text-muted-foreground">{before ?? "—"}</span>
      <span className="text-muted-foreground">→</span>
      <span className="rounded-full bg-primary/10 px-2.5 py-1 text-primary">{cap ?? "—"}</span>
    </div>
  )
}

export function ReviewsPage() {
  const [reviews, setReviews] = useState<ReviewSummary[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    apiGet<ReviewSummary[]>("/api/reviews")
      .then(setReviews)
      .finally(() => setLoading(false))
  }, [])

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-extrabold tracking-tight">Reviews</h1>
        <p className="text-muted-foreground">Your tailored résumés, scored line by line. Pick a job to review.</p>
      </div>

      {loading && <p className="text-sm text-muted-foreground">Loading…</p>}
      {!loading && reviews.length === 0 && (
        <p className="text-sm text-muted-foreground">No reviews imported yet.</p>
      )}

      <div className="grid gap-3">
        {reviews.map((r) => (
          <a key={r.id} href={`#review/${r.id}`}>
            <Card className="flex flex-wrap items-center justify-between gap-3 p-4 transition-colors hover:border-primary">
              <div>
                <div className="text-lg font-bold">
                  {r.company} <span className="font-normal text-muted-foreground">· {r.title}</span>
                </div>
                <div className="mt-0.5 flex items-center gap-2 text-sm text-muted-foreground">
                  <Badge variant="secondary">{r.role}</Badge>
                  <span>{r.lines} lines reviewed</span>
                </div>
              </div>
              <ScorePill before={r.before} cap={r.cap} />
            </Card>
          </a>
        ))}
      </div>
    </div>
  )
}
