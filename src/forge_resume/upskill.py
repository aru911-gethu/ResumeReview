"""Stage 10a upskill plan: prioritized gaps and learn-next list from the skills graph. Pure, no LLM."""

from __future__ import annotations

from forge_resume import graph, ingest, scoring


def upskill_plan(scored_jobs: list[tuple[list[ingest.Requirement], scoring.Answers]]) -> dict[str, list[dict]]:
    g = graph.build_graph(scored_jobs)
    return {"gaps": graph.gaps(g), "learn_next": graph.learn_next(g)}
