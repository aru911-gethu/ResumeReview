import { useEffect, useState } from "react"
import { apiGet, apiPost } from "@/lib/api"
import { Card } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Button } from "@/components/ui/button"
import { toast } from "sonner"

interface Work {
  title: string
  role: string
}
interface Question {
  work_id: string
  kind: string
  question: string
}

export function WorkgraphPage() {
  const [works, setWorks] = useState<Work[]>([])
  const [questions, setQuestions] = useState<Question[]>([])
  const [answers, setAnswers] = useState<Record<string, string>>({})

  async function load() {
    const wg = await apiGet<{ works: Work[] }>("/api/workgraph")
    setWorks(wg.works || [])
    setQuestions(await apiGet<Question[]>("/api/workgraph/questions"))
  }
  useEffect(() => {
    void load()
  }, [])

  async function answer(q: Question) {
    const key = q.work_id + q.kind
    const text = (answers[key] || "").trim()
    if (!text) return
    try {
      await apiPost("/api/workgraph/answer", { work_id: q.work_id, kind: q.kind, text })
      await load()
      toast.success("Saved")
    } catch (err) {
      toast.error(String(err))
    }
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold tracking-tight">Work-graph</h1>

      <section className="space-y-2">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">Works</h2>
        {!works.length && <p className="text-sm text-muted-foreground">(none)</p>}
        <div className="grid gap-1.5">
          {works.map((w, i) => (
            <Card key={i} className="p-2.5 text-sm">
              <span className="font-medium">{w.title}</span>{" "}
              <span className="text-muted-foreground">({w.role})</span>
            </Card>
          ))}
        </div>
      </section>

      <section className="space-y-2">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">Gap questions</h2>
        {!questions.length && <p className="text-sm text-muted-foreground">(no gaps)</p>}
        {questions.map((q) => {
          const key = q.work_id + q.kind
          return (
            <Card key={key} className="space-y-2 p-3">
              <p className="text-sm">{q.question}</p>
              <div className="flex gap-2">
                <Input
                  placeholder="Your answer"
                  value={answers[key] || ""}
                  onChange={(e) => setAnswers((a) => ({ ...a, [key]: e.target.value }))}
                />
                <Button onClick={() => void answer(q)}>Answer</Button>
              </div>
            </Card>
          )
        })}
      </section>
    </div>
  )
}
