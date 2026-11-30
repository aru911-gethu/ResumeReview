import { href, legacyHref, type LegacyView } from "@/hooks/useHashRoute"
import type { User } from "@/lib/types"
import { JobsPage } from "@/pages/JobsPage"
import { JobPage } from "@/pages/JobPage"
import { ReviewsPage } from "@/pages/ReviewsPage"
import { ReviewDetailPage } from "@/pages/ReviewDetailPage"
import { GraphPage } from "@/pages/GraphPage"
import { UpskillPage } from "@/pages/UpskillPage"
import { ProfilePage } from "@/pages/ProfilePage"
import { WorkgraphPage } from "@/pages/WorkgraphPage"
import { SettingsPage } from "@/pages/SettingsPage"

const VIEWS: { view: LegacyView; label: string }[] = [
  { view: "jobs", label: "Jobs" },
  { view: "reviews", label: "Reviews" },
  { view: "graph", label: "Skills graph" },
  { view: "upskill", label: "Upskill" },
  { view: "profile", label: "Profile" },
  { view: "workgraph", label: "Work-graph" },
  { view: "settings", label: "Model settings" },
]

export function LegacyPage({ view, id, user }: { view: LegacyView; id?: string; user: User }) {
  const active = view === "job" ? "jobs" : view === "review" ? "reviews" : view
  const jobId = id != null && /^\d+$/.test(id) ? Number(id) : undefined
  return (
    <div className="ws-legacy">
      <div className="ws-legacy-banner" role="note">
        <p className="ws-eyebrow">Legacy utility</p>
        <p>
          These earlier screens are kept for reference. They are <strong>not part of the released workspace workflow</strong>, their output is not validated workspace evidence, and any model features here remain subject to the server's egress setting (off by default). Model settings on this page are not a permission grant.
        </p>
        <a href={href("today")}>Back to the workspace</a>
      </div>
      <nav aria-label="Legacy utilities" className="ws-subnav">
        {VIEWS.map((v) => (
          <a key={v.view} href={legacyHref(v.view)} aria-current={active === v.view ? "page" : undefined}>{v.label}</a>
        ))}
      </nav>
      <div className="ws-legacy-body">
        {view === "jobs" && <JobsPage />}
        {view === "job" && (jobId != null ? <JobPage id={jobId} /> : <JobsPage />)}
        {view === "reviews" && <ReviewsPage />}
        {view === "review" && (id ? <ReviewDetailPage id={id} /> : <ReviewsPage />)}
        {view === "graph" && <GraphPage />}
        {view === "upskill" && <UpskillPage />}
        {view === "profile" && <ProfilePage />}
        {view === "workgraph" && <WorkgraphPage />}
        {view === "settings" && <SettingsPage user={user} />}
      </div>
    </div>
  )
}
