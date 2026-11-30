// Emits request bodies built by the real Discovery form builders so the Python contract test can post them.
import { intentBody, intentFormFrom, intentProblems, runBody, runProblems, sourceBody, sourceProblems } from "../src/lib/discovery"
import * as F from "./discovery-forms"

console.log(JSON.stringify({
  problems: {
    manual_source: sourceProblems(F.manualSource),
    succeeded_run: runProblems(F.succeededRun),
    failed_run: runProblems(F.failedRun),
    intent: intentProblems(F.intent),
    failed_without_code: runProblems({ ...F.failedRun, error_code: "" }),
    intent_unknowns_unset: intentProblems({ ...F.intent, include_unknowns: null }),
  },
  manual_source: sourceBody(F.manualSource),
  network_source: sourceBody(F.networkSource),
  succeeded_run: runBody(F.succeededRun),
  failed_run: runBody(F.failedRun),
  intent: intentBody(F.intent),
  intent_roundtrip: intentBody(intentFormFrom(intentBody(F.intent))),
}))
