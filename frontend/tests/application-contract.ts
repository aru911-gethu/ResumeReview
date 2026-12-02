import { applicationCreateBody, applicationPatchBody, releasedDownloadUrl, type WsRecord } from "../src/lib/workspace"

const resume: WsRecord = { id: "resume-fixture", kind: "resume", revision: 7, created_at: "", updated_at: "", data: { opportunity: { id: "role-fixture" } } }
const create = (stage: "prepared" | "applied" | "shortlisted" | "interviewing" | "rejected" | "offer" | "withdrawn", confirmed: boolean, releaseId: string) =>
  applicationCreateBody(resume, stage, "  fixture note  ", confirmed, releaseId)
console.log(JSON.stringify({
  prepared: create("prepared", false, "latest-fixture"),
  applied_unconfirmed: create("applied", false, "older-fixture"),
  applied_confirmed: create("applied", true, "older-fixture"),
  shortlisted_confirmed: create("shortlisted", true, "older-fixture"),
  interviewing_confirmed: create("interviewing", true, "older-fixture"),
  withdrawn_before: create("withdrawn", false, "older-fixture"),
  later_stage: applicationPatchBody("offer", false),
  withdrawn_patch: applicationPatchBody("withdrawn", false),
  selected_download: releasedDownloadUrl("résumé /x", "release & 1"),
}))
