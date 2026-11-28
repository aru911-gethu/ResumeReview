"""Work-graph gap questions: deterministic prompts for missing fact kinds. Pure code, no LLM, no network.
"""

from __future__ import annotations

import networkx as nx

from forge_resume import workgraph

QUESTIONS: dict[str, str] = {
    "outcome": "What was the outcome of {title}?",
    "metric": "What metric shows the impact of {title}?",
    "stakeholder": "Who were the key stakeholders for {title}?",
    "decision": "How did you approach or improve {title}?",
}


def gap_questions(g: nx.DiGraph) -> list[dict]:
    questions = []
    for w in workgraph.works(g):
        present = {g.nodes[n].get("kind") for n in g.successors(w["id"])}
        for kind, template in QUESTIONS.items():
            if kind not in present:
                questions.append(
                    {"work_id": w["id"], "kind": kind, "question": template.format(title=w["title"])}
                )
    return questions


def apply_answer(
    g: nx.DiGraph, work_id: str, kind: str, text: str, private: bool | None = None
) -> str:
    return workgraph.add_fact(g, work_id, kind, text, private)
