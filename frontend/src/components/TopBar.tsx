import { useHashRoute } from "@/hooks/useHashRoute"
import type { User } from "@/lib/types"
import { Button } from "@/components/ui/button"

const TABS: { href: string; label: string; key: string }[] = [
  { href: "#jobs", label: "Jobs", key: "jobs" },
  { href: "#reviews", label: "Reviews", key: "reviews" },
  { href: "#graph", label: "Graph", key: "graph" },
  { href: "#upskill", label: "Upskill", key: "upskill" },
  { href: "#profile", label: "Profile", key: "profile" },
  { href: "#workgraph", label: "Work-graph", key: "workgraph" },
  { href: "#settings", label: "Settings", key: "settings" },
]

export function TopBar({ user, onLogout }: { user: User; onLogout: () => void }) {
  const route = useHashRoute()
  const activeKey = route.name === "job" ? "jobs" : route.name === "review" ? "reviews" : route.name

  return (
    <header className="sticky top-0 z-20 border-b bg-background/80 backdrop-blur">
      <div className="mx-auto flex max-w-5xl flex-wrap items-center gap-3 px-4 py-2.5">
        <a href="#jobs" className="flex items-center gap-2 font-bold tracking-tight">
          <span className="grid h-7 w-7 place-items-center rounded-lg bg-gradient-to-br from-[#d83a16] to-[#ff7a4a] text-xs font-extrabold text-white">
            RR
          </span>
          Resume Reviewer
        </a>
        <nav className="mr-auto flex flex-wrap gap-0.5">
          {TABS.map((t) => (
            <a
              key={t.key}
              href={t.href}
              className={
                "rounded-full px-3 py-1.5 text-sm font-semibold transition-colors " +
                (activeKey === t.key
                  ? "bg-primary/10 text-primary"
                  : "text-muted-foreground hover:bg-muted hover:text-foreground")
              }
            >
              {t.label}
            </a>
          ))}
        </nav>
        <div className="flex items-center gap-2 text-sm text-muted-foreground">
          <span>
            {user.username} ({user.role})
          </span>
          <Button variant="outline" size="sm" onClick={onLogout}>
            Log out
          </Button>
        </div>
      </div>
    </header>
  )
}
