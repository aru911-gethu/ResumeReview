# UC-08 Resume Studio review (P0, 2026-12-01)

**Goal.** Paste a job link, get the requirements, start from a master résumé and review it line by line
with the page beside you, the way the Vercel Resume Review app worked, with AI suggestions you pick from.

## Flow
1. **Opportunities → Add a role → Job link → Read job.** LinkedIn job pages are read through LinkedIn's
   public guest view; other https pages directly. A login wall or JavaScript page asks for the text, or uses
   Firecrawl when `FORGE_FIRECRAWL_KEY` is set. The JD stays untrusted data.
2. **✦ Extract requirements with AI** (purpose `requirements`), edit them, save, **Confirm**.
3. **Resume Studio → New draft → Quick start:** pick the job and a master. The master is split into one
   card per bullet or paragraph; role, company and skills blocks stay fixed. Every line starts as "keep".
4. **Review screen** (`#/resumes/<id>`): left, one card per line with Keep original, stored and AI versions,
   ✎ edit myself, ✦ ask AI for another version, and the job question with your answer. Right, the live page
   in the PDF template. **✦ Tailor with AI** proposes up to 12 lines with a reason and the facts used.
5. **Save**, then **Release PDF →** (candidate render, approve, download).

## Decision D-12: picking approves (replaces the exact-approved-wording rule)
The owner chose this on 2026-12-01. Release now requires:
- every line decided (keep, accept, edit or reject);
- kept original text is allowed (your own résumé wording);
- a changed line cites at least one usable fact (auto-linked on save when none is given);
- every number in a changed line appears in the original line or a cited fact;
- no cited fact is rejected, revoked, disputed, missing or in conflict on title or period;
- a changed heading is a standard label.

The draft title is a private label and is never printed. Staged (unconfirmed) facts may support a line
and are counted as "uses N facts you haven't confirmed yet". Claims that aren't numbers (tools, scope) are
not machine-checked: the AI prompt forbids adding them, and the reason and fact links are shown so you
can check.

## AI
- Your Claude subscription, owner grant for `requirements`, `tailor`, `suggest`, `fit` and `refine`, with
  data classes `jd_public` and `career_private`, at 200 requests and 1.5M tokens a day.
- Salary lines are never put in a prompt, and an answer containing salary terms is refused.
- An answer you give to a job question is saved as a staged private fact.
- Fix: the subscription prompt now goes through stdin. On Windows, cmd.exe cut the prompt at its first
  newline, so the model saw only the first line.

## Evidence
- `tests/test_workspace_tailor.py` (9 tests) covers master splitting, a draft from a master, suggest and
  answer, tailor, the gate on picked lines, link reading (LinkedIn and login wall), the private-address
  block and the template preview.
- The updated release-rule tests are in `tests/test_workspace_career.py`.
- Live run on a copy of the data, using the real Wati LinkedIn link:
  - link read: 5,020 characters;
  - 16 requirements extracted;
  - a draft from the Sr AI Technical Product Manager master with 25 reviewable lines;
  - tailor proposed 9 lines, and "ask AI" returned 3 versions;
  - with every AI line picked, nothing blocked release;
  - 3 model calls in total.
