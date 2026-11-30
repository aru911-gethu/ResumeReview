# UC-01 experiment: direct build vs rolecall (2026-11-30)

**Question:** Is building one PRD use case better with rolecall than without it?
**Sample:** one use case, one run each. This is an observation, not a general result.

## Setup
- Shared starting commit `52ab370`: the spec `UC-01-legacy-review-migration.md` and a fixed oracle of 14 tests in
  `tests/test_legacy_review_migration.py`, written before either build. Neither build was allowed to edit the oracle.
- **A (direct):** Claude Opus 5.5 in this session, branch `uc01-direct`.
- **B (rolecall 0.1.0):** a separate clone, `rolecall run ... --yes` on the Claude subscription. Opus architect,
  Sonnet specifier and checker, Haiku builder. Kept here as branch `rolecall/uc01-20261130`.

## Results

| Measure | A direct | B rolecall |
|---|---|---|
| Oracle (14 tests) | 14/14 first run | 14/14, all 4 steps passed on attempt 1 |
| Full suite | 563 passed, 5 skipped | 567 passed, 4 skipped (includes its 3 new tests) |
| Oracle file untouched | yes | yes |
| Wall time after the spec | 2 min 45 s | 13 min 7 s (784 s in models) |
| Model use | Part of this session; not metered separately | 14 calls; est. US$1.50 at API list prices (subscription, so not a charge) |
| Diff | 3 files, +376 −6 | 5 files, +425 −7 |
| Extra tests beyond the oracle | 0 | 3 |
| Project rule: update the AGENTS.md module index | missed | done |
| Restore path keeps `needs_resolution` (decision None) | **bug**: marked resolved | handled and tested |
| Spec: opportunity `title` is the job title | correct | **deviation**: "Company — title" |
| Readable `label` on issues | yes | no |
| `choice.text` when no choice exists (spec ambiguous) | original text | `None` (adopted) |

Real-data dry run (Ford, Citi, Freshworks): both builds produce the same sections, selections and resolutions.
The only differences are the three rows above.

## Reading
- Both builds were correct on everything the oracle checked. The oracle had gaps: restore path, opportunity title
  and no-choice text. Each build fell into a different one.
- rolecall was about 5× slower in wall time and used about US$1.50 of list-price model usage. Its architect
  reviewed the existing code paths more widely, which found the restore case the direct build missed, and it
  followed the repository's documentation rule.
- The direct build was faster and matched the written spec on the opportunity title.
- The most useful output was the comparison itself: the two builds exposed three spec gaps, and those are now
  oracle assertions.

## What was merged
`uc01-direct`, plus rolecall's restore fix, its 3 tests and its AGENTS.md row. `choice.text` for "no choice"
is now `None`, and two oracle assertions were added after the experiment (marked in the test file).
Result: 566 passed, 5 skipped.

## Suggested practice for the next use cases
Write the spec and oracle first. Use rolecall where a wider review of the existing code matters (changes to
shared paths such as Resume Studio PATCH, or migrations). Build small, isolated additions directly. Afterwards,
run the other build's tests against the chosen build.
