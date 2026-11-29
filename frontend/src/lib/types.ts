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

export interface RefineResult {
  reply: string
  declined: boolean
  edits: { unit_id: string; previous_text: string; new_text: string }[]
  units: Unit[]
}
