# Repo reuse audit (2026-11-30)

The earlier plan (in this project's chat history and PLAN.md §8) named what to take from each source: copy
ai-job-search, community-portals and JobSpy (MIT, with credit); re-implement Dossier ideas only (AGPL); reuse
proofcv and the Vercel app (yours). This audit checks each planned item against the code in this repository.
"Legacy only" means it exists in the old screens but not in the workspace, and with AI switched off it does not work.

## A. Your own data never brought into the workspace
| Source | What exists | State |
|---|---|---|
| proofcv `work_repo/cards` | 16 work cards | **Done (UC-04)**: 16 staged private facts, public parts only; all 16 `## Private` sections stayed in proofcv |
| proofcv `work_repo/bullets.jsonl` | 85-line bullet bank | **Done (UC-04)**: 85 staged facts (proofcv "approved" kept as a note) |
| proofcv `data/state/tracker.jsonl` | 21 log rows = 6 real jobs + Acme test rows | **Done (UC-04)**: 6 unconfirmed roles with status history; Acme excluded; salary not copied |
| proofcv `assets/resume_master/` | base + 3 role masters (Product, Program, Solution Architect) | **Done (UC-04)**: 4 master résumés; "Start from a master résumé" in Resume Studio |
| forge profile, 3 reviews | — | Done (UC-01, UC-02) |

## B. Planned features from the repos, not built anywhere
| Feature | Planned source | Licence route |
|---|---|---|
| Job search via legitimate APIs: **Adzuna** (has an India API), **JSearch** (Google for Jobs feed incl. Indian boards), FreeHire | Dossier adapters; community-portals freehire | Dossier is AGPL → re-implement from the APIs' docs; freehire is MIT → port |
| Add a portal for your market (India) | Dossier portals engine; ai-job-search `/add-portal` | Pattern only |
| Job-alert email import (Naukri, iimjobs, LinkedIn alerts) | Dossier/ai-job-search Gmail sync (PRD OD-11 "imported alerts") | Re-implement |
| Cover letter per job | Dossier write-cover-letter; ai-job-search templates; proofcv cover letters | Copy (MIT) / reuse (proofcv) |
| Application email draft | Dossier write-email | Re-implement |
| Application-form free-text answers | ai-job-search 08-application-forms | Copy (MIT) |
| Tracker board, funnel dashboard (30/90/all) | Dossier; ai-job-search /outcome; proofcv tracker | Reuse/copy |
| Morning shortlist / daily job agent (budget-limited) | Dossier agent; proofcv Today | Reuse/re-implement |
| Employer reply classification + draft answer | Dossier | Re-implement |
| Your writing voice (few-shot style) | ai-job-search 02/03; proofcv | Copy/reuse |
| Mock interview, stage-specific | Dossier; ai-job-search /interview | Copy (MIT) |
| Upskill learning plan with resources and study order | ai-job-search /upskill | Copy (MIT) |
| Resume import from PDF/Word (not just pasted text) | Dossier extract-profile | Re-implement (watch lxml DLL block) |
| Export everything / delete all | Dossier | Re-implement (PRD OP-09) |
| Local model option (Ollama) | Dossier | Re-implement (PRD D12, optional) |
| LinkedIn post from a work card | proofcv (U2) | Reuse |

## C. Built in the old app, not in the workspace (and AI-dependent)
Fit scoring (6 questions), tailoring with `serves` tags, refine chat with Undo, company research, interview
prep, posting guard (the workspace never calls `ingest.posting_guard`), echo/ATS keyword check, skills graph and
upskill. PRD TECHNICAL-DESIGN §3.1 says each moves into a workspace domain.

## D. Conflicts to resolve
- **Resume format.** The workspace PDF renderer uses DejaVu Sans with a generic layout. Your standing rule (and the
  Vercel app's format_guard) is your original style: Times New Roman, navy headings. PRD decision D05 (template) is
  open. The renderer template should be your format before any release.
- **Discovery boards.** JobSpy's Indeed/Naukri/LinkedIn scrapers impersonate apps and suggest proxies; your PRD
  forbids that (OD-10, A11.4). Use the legitimate APIs in B instead.

## Suggested order
1. Migrate proofcv cards, bullet bank, tracker and master resumes (your data first, no AI needed).
2. Renderer template in your format (unblocks PDF release).
3. AI consent and budget path (unblocks everything in C and most of B).
4. Discovery for India: Adzuna + JSearch + freehire APIs, plus alert-email import.
5. Then cover letter, application email/form answers, tracker dashboard, mock interview, upskill plan.
