import { useEffect, useState } from "react"
import { hasUnsavedWork, UNSAVED_PROMPT } from "@/hooks/useUnsaved"

export type Section =
  | "today"
  | "opportunities"
  | "resumes"
  | "evidence"
  | "learning"
  | "practice"
  | "settings"
  | "legacy"

export type LegacyView = "jobs" | "job" | "reviews" | "review" | "graph" | "upskill" | "profile" | "workgraph" | "settings"

export interface Route {
  section: Section
  id?: string
  sub?: string
  legacy?: LegacyView
  legacyId?: string
}

const SECTIONS: Section[] = ["today", "opportunities", "resumes", "evidence", "learning", "practice", "settings"]
const LEGACY: LegacyView[] = ["jobs", "job", "reviews", "review", "graph", "upskill", "profile", "workgraph", "settings"]

export function parseRoute(hash: string): Route {
  const raw = hash.replace(/^#\/?/, "")
  const parts = raw.split("/").filter(Boolean).map(decodeURIComponent)
  if (parts[0] === "legacy") {
    const view = (LEGACY as string[]).includes(parts[1] ?? "") ? (parts[1] as LegacyView) : "jobs"
    return { section: "legacy", legacy: view, legacyId: parts[2] }
  }
  // Hashes produced by the pre-workspace screens (#jobs, #job/3, #review/x) stay reachable as legacy utilities.
  if (!hash.startsWith("#/") && parts.length > 0 && (LEGACY as string[]).includes(parts[0])) {
    return { section: "legacy", legacy: parts[0] as LegacyView, legacyId: parts[1] }
  }
  if ((SECTIONS as string[]).includes(parts[0] ?? "")) {
    return { section: parts[0] as Section, id: parts[1], sub: parts[2] }
  }
  return { section: "today" }
}

export function href(section: Section, id?: string, sub?: string): string {
  return "#/" + [section, id, sub].filter(Boolean).map((p) => encodeURIComponent(p as string)).join("/")
}

export function legacyHref(view: LegacyView, id?: string | number): string {
  return id == null ? `#/legacy/${view}` : `#/legacy/${view}/${encodeURIComponent(String(id))}`
}

export function useHashRoute(): Route {
  const [route, setRoute] = useState<Route>(() => parseRoute(window.location.hash))
  useEffect(() => {
    let current = window.location.hash
    const onChange = () => {
      if (window.location.hash === current) return
      if (hasUnsavedWork() && !window.confirm(UNSAVED_PROMPT)) {
        history.replaceState(null, "", current || "#/today")
        return
      }
      current = window.location.hash
      setRoute(parseRoute(current))
      document.getElementById("ws-main")?.focus({ preventScroll: true })
      window.scrollTo({ top: 0 })
    }
    window.addEventListener("hashchange", onChange)
    return () => window.removeEventListener("hashchange", onChange)
  }, [])
  return route
}

export function navigate(hash: string): void {
  window.location.hash = hash
}
