export interface User {
  id: number
  username: string
  role: string
}

export interface Settings {
  backend: string
  has_key: boolean
  model: string
  models: string[]
}

export interface JobSummary {
  id: number
  title: string
  company: string
  fit: number
}

export interface Requirement {
  n: number
  kind: string
  text: string
}

export interface Unit {
  id: string
  label: string
  text: string
  serves: string[]
  unverified: string[]
}

export interface Answers {
  requirements: { n: number; covered: boolean }[]
}

export interface Job {
  id: number
  title: string
  company: string
  raw_jd: string
  requirements: Requirement[]
  answers: Answers
  fit: number
  units: Unit[]
}

export interface GraphItem {
  skill: string
  jobs: string[]
  demand: number
}

export interface GraphData {
  best_at: GraphItem[]
  gaps: GraphItem[]
  learn_next: GraphItem[]
}

export interface Basics {
  name: string
  email: string
  headline: string
}

export interface Experience {
  role: string
  company: string
  start_date: string
  end_date: string
  bullets: string[]
}

export interface Project {
  name: string
  description: string
  bullets: string[]
}

export interface Profile {
  basics: Basics
  experience: Experience[]
  projects: Project[]
  skills: string[]
  facts: string[]
}

export interface ReviewSummary {
  id: string
  company: string
  title: string
  role: string
  before: number | null
  now: number | null
  cap: number | null
  lines: number
}

export interface ReviewAlt {
  s: number | null
  t: string
}

export interface ReviewItem {
  l: string // label (which resume line/section)
  find: string | null // exact current text to locate; null = a new line
  b: string // current/base version
  bs: number | null // current score
  a: string // recommended rewrite
  as: number | null // recommended score
  alts?: ReviewAlt[]
  why?: string
  serves?: number[]
  bank?: string[]
  q?: string // optional interview question that would raise the score
  after?: string // anchor for a new line
}

export interface ReviewReq {
  n: number
  term: string
  text: string
  kind: string
  base: string // yes | partly | no
  ev?: string
}

export interface ReviewMeta {
  before: number | null
  now: number | null
  cap: number | null
  ceiling?: string
  why?: string[]
  worth?: string[]
  reqs?: ReviewReq[]
}

export interface ReviewDoc {
  job: { id: string; company: string; title: string; role: string; jd?: string }
  profile: { base: string; lens?: string; name?: string }
  review: { meta: ReviewMeta; items: ReviewItem[] }
  decisions?: { choices?: Record<number, string> } | null
}

export interface RefineResult {
  reply: string
  declined: boolean
  edits: { unit_id: string; previous_text: string; new_text: string }[]
  units: Unit[]
}
