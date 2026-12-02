export const WS = "/api/workspace"

export interface WsRecord<T = Record<string, unknown>> {
  id: string
  kind: string
  revision: number
  created_at: string
  updated_at: string
  data: T
}

export class WsError extends Error {
  status: number
  body: unknown
  constructor(message: string, status: number, body: unknown) {
    super(message)
    this.status = status
    this.body = body
  }
  get isConflict() {
    return this.status === 412
  }
  get missingPrecondition() {
    return this.status === 428
  }
}

export function reasonText(x: unknown): string {
  if (typeof x === "string") return x
  const o = x && typeof x === "object" ? (x as Record<string, unknown>) : {}
  if (typeof o.message === "string") return o.message
  if (typeof o.msg === "string") return o.msg
  if (typeof o.detail === "string") return o.detail
  if (typeof o.code === "string") return o.code.replace(/_/g, " ")
  return JSON.stringify(x)
}

function describe(status: number, body: unknown): string {
  if (body && typeof body === "object" && "detail" in body) {
    const detail = (body as { detail: unknown }).detail
    if (typeof detail === "string") return detail
    if (Array.isArray(detail)) return detail.map(reasonText).join("; ")
    if (detail && typeof detail === "object") {
      const d = detail as Record<string, unknown>
      const reasons = Array.isArray(d.reasons) ? d.reasons.map(reasonText) : []
      const head = typeof d.message === "string" ? d.message : reasonText(d)
      return reasons.length ? `${head}: ${reasons.join("; ")}` : head
    }
  }
  if (status === 0) return "The workspace service could not be reached."
  return `Request failed with HTTP ${status}`
}

async function request<T>(method: string, path: string, body?: unknown, revision?: number): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" }
  const file = body instanceof Blob ? body : null
  if (body !== undefined) headers["Content-Type"] = file ? file.type : "application/json"
  if (method !== "GET") headers["X-Forge-Request"] = "same-origin"
  if (revision !== undefined) headers["If-Match"] = `"${revision}"`
  let res: Response
  try {
    res = await fetch(WS + path, {
      method,
      headers,
      credentials: "same-origin",
      mode: "same-origin",
      body: body === undefined ? undefined : file ?? JSON.stringify(body),
    })
  } catch {
    throw new WsError(describe(0, null), 0, null)
  }
  const text = await res.text()
  let parsed: unknown = null
  if (text) {
    try {
      parsed = JSON.parse(text)
    } catch {
      parsed = text
    }
  }
  if (!res.ok) throw new WsError(describe(res.status, parsed), res.status, parsed)
  return parsed as T
}

export const ws = {
  get: <T>(path: string) => request<T>("GET", path),
  post: <T>(path: string, body: unknown = {}, revision?: number) => request<T>("POST", path, body, revision),
  upload: <T>(path: string, file: Blob) => request<T>("POST", path, file),
  patch: <T>(path: string, body: unknown, revision: number) => request<T>("PATCH", path, body, revision),
  put: <T>(path: string, body: unknown, revision?: number) => request<T>("PUT", path, body, revision),
  del: <T>(path: string, revision?: number) => request<T>("DELETE", path, undefined, revision),
}

export function candidatePdfUrl(resumeId: string, candidateId: string) {
  return `${WS}/resumes/${encodeURIComponent(resumeId)}/candidate/${encodeURIComponent(candidateId)}`
}

export function releasedDownloadUrl(resumeId: string, releaseId?: string) {
  const path = `${WS}/resumes/${encodeURIComponent(resumeId)}/download`
  return releaseId ? `${path}?release_id=${encodeURIComponent(releaseId)}` : path
}

export function str(v: unknown, fallback = ""): string {
  return typeof v === "string" ? v : typeof v === "number" ? String(v) : fallback
}

export function arr<T = unknown>(v: unknown): T[] {
  return Array.isArray(v) ? (v as T[]) : []
}

export function obj(v: unknown): Record<string, unknown> {
  return v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : {}
}

export function recordStatus(data: Record<string, unknown>): string {
  return str(data.status) || str(data.state) || str(data.decision) || "not reported"
}

export function evidenceTitle(rec: { id: string; data: Record<string, unknown> }): string {
  return str(obj(rec.data.fact).title) || str(rec.data.title) || rec.id
}

export function shortId(id: string) {
  return id.length > 10 ? id.slice(0, 8) : id
}

export function when(iso: string | undefined) {
  if (!iso) return "—"
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })
}

export const APPLICATION_STAGES = ["prepared", "applied", "shortlisted", "interviewing", "rejected", "offer", "withdrawn"] as const
export type ApplicationStage = (typeof APPLICATION_STAGES)[number]

// Direct post-application stages require a user assertion; later updates may rely on confirmed history.
function appliedConfirmation(stage: string, confirmed: boolean) {
  return stage === "prepared" || stage === "withdrawn" ? {} : { confirm_applied: confirmed }
}

export function applicationCreateBody(resume: WsRecord, stage: ApplicationStage, notes: string, confirmed: boolean, releaseId?: string) {
  const body: Record<string, unknown> = {
    opportunity_id: str(obj(resume.data.opportunity).id),
    resume_id: resume.id,
    stage,
    ...appliedConfirmation(stage, confirmed),
  }
  if (releaseId) body.release_id = releaseId
  if (notes.trim()) body.notes = notes.trim()
  return body
}

export function applicationPatchBody(stage: ApplicationStage, confirmed: boolean) {
  return { stage, ...appliedConfirmation(stage, confirmed) }
}

export function applicationResumeId(app: WsRecord): string {
  return str(obj(app.data.package).resume_id)
}
