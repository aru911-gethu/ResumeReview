// Request builders and client-side checks for /api/workspace/discovery.
// They mirror workspace_discovery.py's pydantic models so most invalid input is caught before a round trip;
// the server remains the authority.

export const DISCOVERY = "/discovery"

export const CAPABILITIES = ["manual_import", "freehire", "adzuna", "greenhouse", "lever", "ashby", "career_page", "crawler", "other_board"] as const
export type Capability = (typeof CAPABILITIES)[number]
export const NETWORK_CAPABILITIES: readonly Capability[] = ["greenhouse", "lever", "ashby", "freehire", "adzuna", "career_page", "crawler", "other_board"]
// UC-07: official read APIs the owner can switch on after acknowledging the provider's terms.
export const FETCHABLE: readonly Capability[] = ["greenhouse", "lever", "ashby", "freehire", "adzuna"]
export const BOARD_SOURCES: readonly Capability[] = ["greenhouse", "lever", "ashby"]
export const SEARCH_SOURCES: readonly Capability[] = ["freehire", "adzuna"]
export const CAPABILITY_LABEL: Record<Capability, string> = {
  manual_import: "Manual paste / job-alert emails",
  freehire: "freehire search (many ATS boards)",
  adzuna: "Adzuna search (needs a free API key)",
  greenhouse: "Greenhouse board (one employer)",
  lever: "Lever board (one employer)",
  ashby: "Ashby board (one employer)",
  career_page: "Career page fetch",
  crawler: "Crawler",
  other_board: "Other job board",
}
export const TERMS_URL: Partial<Record<Capability, string>> = {
  greenhouse: "https://developers.greenhouse.io/job-board.html",
  lever: "https://github.com/lever/postings-api",
  ashby: "https://developers.ashbyhq.com/docs/public-job-posting-api",
  freehire: "https://freehire.me",
  adzuna: "https://developer.adzuna.com/docs/terms_of_service",
}
export const isFetchable = (c: string) => (FETCHABLE as readonly string[]).includes(c)
export const isBoard = (c: string) => (BOARD_SOURCES as readonly string[]).includes(c)
export const isSearch = (c: string) => (SEARCH_SOURCES as readonly string[]).includes(c)

export const EMPLOYMENT_TYPES = ["full_time", "part_time", "contract", "temporary", "internship"] as const
export type EmploymentType = (typeof EMPLOYMENT_TYPES)[number]
export const PAY_PERIODS = ["hour", "day", "week", "month", "year"] as const
export type PayPeriod = (typeof PAY_PERIODS)[number]
export const REMOTE_MODES = ["unknown", "onsite", "hybrid", "remote"] as const
export type RemoteMode = (typeof REMOTE_MODES)[number]
export const SPONSORSHIP = ["unknown", "available", "not_available"] as const
export type Sponsorship = (typeof SPONSORSHIP)[number]
export const WEIGHT_KEYS = ["title", "employer", "industry", "keyword", "seniority", "freshness", "confidence"] as const
export type WeightKey = (typeof WEIGHT_KEYS)[number]
export type DateBasis = "source_field" | "user_entered"

const COUNTRY = /^([A-Z]{2}|\*)$/
const CURRENCY = /^[A-Za-z]{3}$/
const RUN_KEY = /^[A-Za-z0-9._:-]{8,128}$/
const MAX_RAW_BYTES = 200_000

export const isNetwork = (c: string) => (NETWORK_CAPABILITIES as readonly string[]).includes(c)

export function splitList(text: string): string[] {
  return text.split(/[,\n]/).map((s) => s.trim()).filter(Boolean)
}

export function countries(text: string): { values: string[]; invalid: string[] } {
  const values = [...new Set(splitList(text).map((c) => c.toUpperCase()))]
  return { values: values.filter((c) => COUNTRY.test(c)).sort(), invalid: values.filter((c) => !COUNTRY.test(c)) }
}

const blank = (s: string) => (s.trim() ? s.trim() : null)
const num = (s: string): number | null => (s.trim() === "" ? null : Number(s))

export function newRunKey(): string {
  return `ui-${crypto.randomUUID()}`
}

// --- Sources -------------------------------------------------------------------------

export interface SourceForm {
  name: string
  capability: Capability
  employer: string
  board_id: string
  query?: string
  country?: string
  acknowledge_terms?: boolean
  enabled: boolean
  interval_hours: string
  notes: string
}

export const emptySource = (): SourceForm => ({ name: "", capability: "manual_import", employer: "", board_id: "", query: "", country: "in", acknowledge_terms: false, enabled: true, interval_hours: "", notes: "" })

export function sourceProblems(f: SourceForm): string[] {
  const out: string[] = []
  if (!f.name.trim()) out.push("Name is required.")
  if (f.enabled && isNetwork(f.capability) && !isFetchable(f.capability)) out.push("This connector type stays off: it has not been reviewed.")
  if (f.enabled && isFetchable(f.capability) && !f.acknowledge_terms) out.push("Tick that you have read the provider's terms to switch this source on.")
  if (isBoard(f.capability) && !f.board_id.trim()) out.push("Board ID is required: the employer's name on that board, e.g. the part after /boards/ or /postings/ in its job URL.")
  if (isSearch(f.capability) && !(f.query ?? "").trim()) out.push("Search words are required, e.g. program manager.")
  if (isSearch(f.capability) && !/^[A-Za-z]{2}$/.test((f.country ?? "").trim())) out.push("Country must be a two-letter code, e.g. in.")
  const h = num(f.interval_hours)
  if (h !== null && !(Number.isInteger(h) && h >= 1 && h <= 720)) out.push("Reminder interval must be a whole number of hours from 1 to 720.")
  return out
}

export function sourceBody(f: SourceForm): Record<string, unknown> {
  const h = num(f.interval_hours)
  return {
    name: f.name.trim(),
    capability: f.capability,
    employer: blank(f.employer),
    board_id: blank(f.board_id),
    query: isSearch(f.capability) ? blank(f.query ?? "") : null,
    country: isSearch(f.capability) ? (f.country ?? "in").trim().toLowerCase() || "in" : null,
    acknowledge_terms: isFetchable(f.capability) && f.acknowledge_terms === true,
    // A network source is only ever sent enabled when it is fetchable and its terms were acknowledged.
    enabled: isNetwork(f.capability) ? isFetchable(f.capability) && f.acknowledge_terms === true && f.enabled : f.enabled,
    schedule: h === null ? null : { interval_hours: h },
    notes: blank(f.notes),
  }
}

// --- Listings and runs ---------------------------------------------------------------

export interface ListingForm {
  raw: string
  employer: string
  title: string
  requisition_id: string
  apply_url: string
  locations: string
  remote_mode: RemoteMode
  remote_countries: string
  employment_type: EmploymentType | ""
  seniority: string
  industry: string
  sponsorship: Sponsorship
  salary_min: string
  salary_max: string
  salary_currency: string
  salary_period: PayPeriod | ""
  posted_at: string
  posted_at_basis: DateBasis | ""
  updated_at: string
  updated_at_basis: DateBasis | ""
  closed_signal: boolean
}

export const emptyListing = (): ListingForm => ({
  raw: "", employer: "", title: "", requisition_id: "", apply_url: "", locations: "", remote_mode: "unknown", remote_countries: "",
  employment_type: "", seniority: "", industry: "", sponsorship: "unknown", salary_min: "", salary_max: "", salary_currency: "",
  salary_period: "", posted_at: "", posted_at_basis: "", updated_at: "", updated_at_basis: "", closed_signal: false,
})

// One location per line: "Label" or "Label | CC".
export function parseLocations(text: string): { locations: { label: string; country: string | null }[]; invalid: string[] } {
  const locations: { label: string; country: string | null }[] = []
  const invalid: string[] = []
  for (const line of text.split("\n").map((l) => l.trim()).filter(Boolean)) {
    const [label, cc] = line.split("|").map((p) => p.trim())
    const country = cc ? cc.toUpperCase() : null
    if (!label || (country !== null && !COUNTRY.test(country))) invalid.push(line)
    else locations.push({ label, country })
  }
  return { locations, invalid }
}

function isoDate(s: string): boolean {
  if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return !Number.isNaN(new Date(`${s}T00:00:00Z`).getTime())
  return /^\d{4}-\d{2}-\d{2}T/.test(s) && !Number.isNaN(new Date(s).getTime())
}

export function listingProblems(f: ListingForm): string[] {
  const out: string[] = []
  if (!f.raw.trim()) out.push("Paste the listing text exactly as you found it.")
  if (new TextEncoder().encode(f.raw).length > MAX_RAW_BYTES) out.push("Listing text exceeds 200,000 bytes.")
  if (!f.employer.trim()) out.push("Employer is required.")
  if (!f.title.trim()) out.push("Title is required.")
  if (f.apply_url.trim() && !/^https?:\/\/[^\s/]+/i.test(f.apply_url.trim())) out.push("Apply URL must be an absolute http(s) URL.")
  const locs = parseLocations(f.locations)
  if (locs.invalid.length) out.push(`Location lines need "Label" or "Label | CC" (ISO 3166-1 alpha-2): ${locs.invalid.join("; ")}`)
  const rc = countries(f.remote_countries)
  if (rc.invalid.length) out.push(`Remote countries must be two-letter codes or *: ${rc.invalid.join(", ")}`)
  const lo = num(f.salary_min)
  const hi = num(f.salary_max)
  if ((lo !== null && !(lo >= 0)) || (hi !== null && !(hi >= 0))) out.push("Salary amounts must be non-negative numbers.")
  if (lo !== null && hi !== null && lo > hi) out.push("Salary minimum exceeds maximum.")
  if (f.salary_currency.trim() && !CURRENCY.test(f.salary_currency.trim())) out.push("Currency must be a three-letter code.")
  for (const [field, basis, label] of [
    ["posted_at", "posted_at_basis", "Posted date"],
    ["updated_at", "updated_at_basis", "Updated date"],
  ] as const) {
    const value = f[field].trim()
    if (value && !isoDate(value)) out.push(`${label} must be ISO 8601 (YYYY-MM-DD).`)
    if (!!value !== !!f[basis]) out.push(`${label} and its basis must be given together.`)
  }
  return out
}

export function listingBody(f: ListingForm): Record<string, unknown> {
  const lo = num(f.salary_min)
  const hi = num(f.salary_max)
  const hasSalary = lo !== null || hi !== null || !!f.salary_currency.trim() || !!f.salary_period
  return {
    raw: f.raw,
    employer: f.employer.trim(),
    title: f.title.trim(),
    requisition_id: blank(f.requisition_id),
    apply_url: blank(f.apply_url),
    locations: parseLocations(f.locations).locations,
    remote: { mode: f.remote_mode, countries: countries(f.remote_countries).values },
    employment_type: f.employment_type || null,
    seniority: blank(f.seniority),
    industry: blank(f.industry),
    sponsorship: f.sponsorship,
    salary: hasSalary ? { min: lo, max: hi, currency: f.salary_currency.trim() ? f.salary_currency.trim().toUpperCase() : null, pay_period: f.salary_period || null } : null,
    posted_at: blank(f.posted_at),
    posted_at_basis: f.posted_at.trim() ? f.posted_at_basis || null : null,
    updated_at: blank(f.updated_at),
    updated_at_basis: f.updated_at.trim() ? f.updated_at_basis || null : null,
    closed_signal: f.closed_signal,
  }
}

export interface RunForm {
  run_key: string
  outcome: "succeeded" | "failed"
  complete_snapshot: boolean
  error_code: string
  listings: ListingForm[]
}

export function runProblems(r: RunForm): string[] {
  const out: string[] = []
  if (!RUN_KEY.test(r.run_key)) out.push("Run key must be 8–128 letters, digits or . _ : -")
  if (r.outcome === "failed") {
    if (!r.error_code.trim()) out.push("A failed check needs an error code describing what went wrong.")
    if (r.listings.length) out.push("A failed check cannot carry listings.")
  } else {
    if (r.listings.length > 500) out.push("At most 500 listings per check.")
    r.listings.forEach((l, i) => listingProblems(l).forEach((p) => out.push(`Listing ${i + 1}: ${p}`)))
  }
  return out
}

export function runBody(r: RunForm): Record<string, unknown> {
  return {
    run_key: r.run_key,
    outcome: r.outcome,
    complete_snapshot: r.outcome === "succeeded" && r.complete_snapshot,
    error_code: r.outcome === "failed" ? r.error_code.trim() : null,
    listings: r.outcome === "succeeded" ? r.listings.map(listingBody) : [],
  }
}

// --- Intents -------------------------------------------------------------------------

export interface IntentForm {
  name: string
  eligible_countries: string
  excluded_employers: string
  employment_types: EmploymentType[]
  requires_sponsorship: boolean
  min_amount: string
  min_currency: string
  min_period: PayPeriod | ""
  title_synonyms: string
  seniority: string
  industries: string
  preferred_employers: string
  keywords: string
  include_unknowns: boolean | null
  weights: Partial<Record<WeightKey, string>>
}

export const emptyIntent = (): IntentForm => ({
  name: "", eligible_countries: "", excluded_employers: "", employment_types: [], requires_sponsorship: false,
  min_amount: "", min_currency: "", min_period: "", title_synonyms: "", seniority: "", industries: "",
  preferred_employers: "", keywords: "", include_unknowns: null, weights: {},
})

const join = (v: unknown) => (Array.isArray(v) ? v.map(String).join(", ") : "")

export function intentFormFrom(data: Record<string, unknown>): IntentForm {
  const hard = (data.hard ?? {}) as Record<string, unknown>
  const soft = (data.soft ?? {}) as Record<string, unknown>
  const floor = (hard.min_salary ?? null) as Record<string, unknown> | null
  const weights = (data.weights ?? {}) as Record<string, unknown>
  return {
    name: String(data.name ?? ""),
    eligible_countries: join(hard.eligible_countries),
    excluded_employers: join(hard.excluded_employers),
    employment_types: (Array.isArray(hard.employment_types) ? hard.employment_types : []) as EmploymentType[],
    requires_sponsorship: hard.requires_sponsorship === true,
    min_amount: floor ? String(floor.amount ?? "") : "",
    min_currency: floor ? String(floor.currency ?? "") : "",
    min_period: floor ? ((floor.pay_period as PayPeriod) ?? "") : "",
    title_synonyms: join(soft.title_synonyms),
    seniority: join(soft.seniority),
    industries: join(soft.industries),
    preferred_employers: join(soft.preferred_employers),
    keywords: join(soft.keywords),
    include_unknowns: typeof data.include_unknowns === "boolean" ? data.include_unknowns : null,
    weights: Object.fromEntries(Object.entries(weights).filter(([k]) => (WEIGHT_KEYS as readonly string[]).includes(k)).map(([k, v]) => [k, String(v)])),
  }
}

export function intentProblems(f: IntentForm): string[] {
  const out: string[] = []
  if (!f.name.trim()) out.push("Name the search.")
  if (f.include_unknowns === null) out.push("Choose whether listings with unknown must-have fields are shown or excluded.")
  const ec = countries(f.eligible_countries)
  if (ec.invalid.length) out.push(`Eligible countries must be two-letter codes or *: ${ec.invalid.join(", ")}`)
  const anyFloor = f.min_amount.trim() || f.min_currency.trim() || f.min_period
  if (anyFloor) {
    const amount = num(f.min_amount)
    if (amount === null || !(amount > 0)) out.push("Minimum salary amount must be greater than zero.")
    if (!CURRENCY.test(f.min_currency.trim())) out.push("Minimum salary currency must be a three-letter code.")
    if (!f.min_period) out.push("Minimum salary needs a pay period.")
  }
  for (const [k, v] of Object.entries(f.weights)) {
    if (v === undefined || v.trim() === "") continue
    const n = Number(v)
    if (!(n >= 0 && n <= 100)) out.push(`Weight “${k}” must be between 0 and 100.`)
  }
  return out
}

export function intentBody(f: IntentForm): Record<string, unknown> {
  const amount = num(f.min_amount)
  const weights: Record<string, number> = {}
  for (const k of WEIGHT_KEYS) {
    const v = f.weights[k]
    if (v !== undefined && v.trim() !== "") weights[k] = Number(v)
  }
  return {
    name: f.name.trim(),
    hard: {
      eligible_countries: countries(f.eligible_countries).values,
      excluded_employers: splitList(f.excluded_employers),
      employment_types: f.employment_types,
      requires_sponsorship: f.requires_sponsorship,
      min_salary: amount !== null && f.min_period ? { amount, currency: f.min_currency.trim().toUpperCase(), pay_period: f.min_period } : null,
    },
    soft: {
      title_synonyms: splitList(f.title_synonyms),
      seniority: splitList(f.seniority),
      industries: splitList(f.industries),
      preferred_employers: splitList(f.preferred_employers),
      keywords: splitList(f.keywords),
    },
    include_unknowns: f.include_unknowns === true,
    weights,
  }
}

// --- Display -------------------------------------------------------------------------

const REASON_TEXT: Record<string, string> = {
  closed: "closed",
  hard_constraint_location: "location outside eligible countries",
  hard_constraint_employer: "employer excluded",
  hard_constraint_employment_type: "employment type not wanted",
  hard_constraint_work_authorization: "no sponsorship offered",
  hard_constraint_salary: "pay below your floor",
}

export function exclusionText(code: string): string {
  if (code.startsWith("unknown_excluded_by_user:")) return `${code.split(":")[1].replace(/_/g, " ")} unknown — excluded by your choice`
  return REASON_TEXT[code] ?? code.replace(/_/g, " ")
}

export function coverageStateText(state: string): string {
  switch (state) {
    case "disabled_pending_terms_review": return "off — switch on after reading the provider's terms"
    case "disabled": return "disabled by you"
    case "never_checked": return "never checked"
    case "succeeded": return "last check succeeded"
    case "failed": return "last check failed"
    default: return state.replace(/_/g, " ")
  }
}
