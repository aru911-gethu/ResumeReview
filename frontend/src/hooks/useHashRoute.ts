import { useEffect, useState } from "react"

export interface Route {
  name: "jobs" | "job" | "reviews" | "review" | "graph" | "upskill" | "profile" | "workgraph" | "settings"
  id?: number
  reviewId?: string
}

function parse(hash: string): Route {
  const jobMatch = hash.match(/^#job\/(\d+)$/)
  if (jobMatch) return { name: "job", id: Number(jobMatch[1]) }
  const reviewMatch = hash.match(/^#review\/(.+)$/)
  if (reviewMatch) return { name: "review", reviewId: reviewMatch[1] }
  const key = hash.replace(/^#/, "")
  if (["reviews", "graph", "upskill", "profile", "workgraph", "settings"].includes(key)) {
    return { name: key as Route["name"] }
  }
  return { name: "jobs" }
}

export function useHashRoute(): Route {
  const [route, setRoute] = useState<Route>(() => parse(window.location.hash))
  useEffect(() => {
    const onChange = () => setRoute(parse(window.location.hash))
    window.addEventListener("hashchange", onChange)
    return () => window.removeEventListener("hashchange", onChange)
  }, [])
  return route
}

export function navigate(hash: string): void {
  window.location.hash = hash
}
