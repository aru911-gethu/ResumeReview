// Synthetic form inputs for the discovery contract test. None of this is a real posting or employer.
import { emptyIntent, emptyListing, emptySource, type IntentForm, type RunForm, type SourceForm } from "../src/lib/discovery"

export const manualSource: SourceForm = { ...emptySource(), name: "FIXTURE manual source", employer: "Fixture Co", interval_hours: "24", notes: "fixture only" }
export const networkSource: SourceForm = { ...emptySource(), name: "FIXTURE board", capability: "greenhouse", board_id: "fixture-board", enabled: true }

export const succeededRun: RunForm = {
  run_key: "ui-fixture-run-0001",
  outcome: "succeeded",
  complete_snapshot: true,
  error_code: "",
  listings: [
    {
      ...emptyListing(),
      raw: "FIXTURE ONLY: Fixture Co / Technical Program Manager / REQ-1 / IN",
      employer: "Fixture Co",
      title: "Technical Program Manager",
      requisition_id: "REQ-1",
      apply_url: "https://jobs.fixture.invalid/req-1?utm_source=x",
      locations: "Fixture City | in",
      remote_mode: "hybrid",
      employment_type: "full_time",
      sponsorship: "unknown",
      salary_min: "100",
      salary_max: "200",
      salary_currency: "usd",
      salary_period: "year",
      posted_at: "2026-11-01",
      posted_at_basis: "source_field",
    },
    { ...emptyListing(), raw: "FIXTURE ONLY: Fixture Co / Product Manager", employer: "Fixture Co", title: "Product Manager", remote_mode: "remote", remote_countries: "*" },
  ],
}

export const failedRun: RunForm = { run_key: "ui-fixture-run-0002", outcome: "failed", complete_snapshot: true, error_code: "site_unavailable", listings: [] }

export const intent: IntentForm = {
  ...emptyIntent(),
  name: "FIXTURE search",
  eligible_countries: "in, us",
  excluded_employers: "Excluded Fixture Ltd",
  employment_types: ["full_time"],
  min_amount: "50",
  min_currency: "usd",
  min_period: "year",
  title_synonyms: "Technical Program Manager, TPM",
  keywords: "platform",
  include_unknowns: true,
  weights: { title: "5", freshness: "" },
}
