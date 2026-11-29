import { useEffect, useState } from "react"
import { apiGet, apiPost } from "@/lib/api"
import type { Profile } from "@/lib/types"
import { Card } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Textarea } from "@/components/ui/textarea"
import { Button } from "@/components/ui/button"
import { toast } from "sonner"

export function ProfilePage() {
  const [profile, setProfile] = useState<Profile | null>(null)
  const [paste, setPaste] = useState("")
  const [busy, setBusy] = useState(false)

  async function load() {
    setProfile(await apiGet<Profile>("/api/profile"))
  }
  useEffect(() => {
    void load()
  }, [])

  async function importResume() {
    if (!paste.trim()) return
    setBusy(true)
    try {
      setProfile(await apiPost<Profile>("/api/profile/import", { text: paste }))
      setPaste("")
      toast.success("Profile imported")
    } catch (err) {
      toast.error(String(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold tracking-tight">Profile</h1>

      {profile && (
        <Card className="space-y-5 p-5">
          <div>
            <div className="text-lg font-bold">{profile.basics.name || "—"}</div>
            <div className="text-sm text-muted-foreground">{profile.basics.headline}</div>
            <div className="text-sm text-muted-foreground">{profile.basics.email}</div>
          </div>

          {profile.skills.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {profile.skills.map((s, i) => (
                <Badge key={i} variant="secondary">
                  {s}
                </Badge>
              ))}
            </div>
          )}

          {profile.experience.length > 0 && (
            <div className="space-y-3">
              <h2 className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">Experience</h2>
              {profile.experience.map((e, i) => (
                <div key={i}>
                  <div className="font-semibold">
                    {e.role} · <span className="text-muted-foreground">{e.company}</span>
                  </div>
                  <ul className="mt-1 list-inside list-disc space-y-0.5 text-sm text-muted-foreground">
                    {e.bullets.map((b, j) => (
                      <li key={j}>{b}</li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          )}

          {profile.projects.length > 0 && (
            <div className="space-y-3">
              <h2 className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">Projects</h2>
              {profile.projects.map((p, i) => (
                <div key={i}>
                  <div className="font-semibold">{p.name}</div>
                  {p.description && <div className="text-sm text-muted-foreground">{p.description}</div>}
                  <ul className="mt-1 list-inside list-disc space-y-0.5 text-sm text-muted-foreground">
                    {p.bullets.map((b, j) => (
                      <li key={j}>{b}</li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          )}
        </Card>
      )}

      <Card className="space-y-3 p-4">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-muted-foreground">
          Import from pasted resume
        </h2>
        <Textarea
          placeholder="Paste your resume as text or Markdown to replace the profile…"
          value={paste}
          onChange={(e) => setPaste(e.target.value)}
          className="min-h-28"
        />
        <Button onClick={() => void importResume()} disabled={busy} className="w-fit">
          {busy ? "Importing…" : "Import"}
        </Button>
      </Card>
    </div>
  )
}
