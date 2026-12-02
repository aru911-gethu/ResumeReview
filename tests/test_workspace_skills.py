"""UC-13 S4.1: one skill registry per owner. No model call; a skill has no level."""
import json
import sys

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from forge_resume import cli, workspace_career as career, workspace_learning as learning
from forge_resume import workspace_skills as skills, workspace_store as store
from test_workspace_fit import H, W, _user

TRANSCRIPT = "\n".join([
    "[00:01:00] Teacher: Kafka consumers commit offsets after the side effect.",
    "[00:02:00] Teacher: An idempotent consumer stores each message key before it acts.",
])
QUOTE = "An idempotent consumer stores each message key before it acts."
MISSING = "0" * 32


@pytest.fixture
def client():
    app = FastAPI()
    for module in (career, learning, skills):
        app.include_router(module.build_router(_user))
    return TestClient(app)


def _as(user, revision=None):
    return {**H(revision), "X-Test-User": str(user)}


def _skill(client, name, code=201, user=1):
    made = client.post(f"{W}/skills", headers=_as(user), json={"name": name})
    assert made.status_code == code, made.text
    return made.json()


def _list(client, user=1):
    out = client.get(f"{W}/skills", headers=_as(user))
    assert out.status_code == 200, out.text
    return {s["id"]: s for s in out.json()}


def _fact(client, *skill_ids, code=201):
    made = client.post(f"{W}/evidence", headers=H(), json={"title": "Reviews", "text": "Ran weekly incident reviews.",
                                                           "skill_ids": list(skill_ids)})
    assert made.status_code == code, made.text
    return made.json()


def _opportunity(client, *requirements, code=201):
    made = client.post(f"{W}/opportunities", headers=H(), json={
        "title": "TPM", "company": "Northwind", "jd": "Run the platform program.",
        "lens": "technical-program-manager", "requirements": list(requirements)})
    assert made.status_code == code, made.text
    return made.json()


def _confirm(client, opp, *requirements, code=200):
    made = client.post(f"{W}/opportunities/{opp['id']}/confirm", headers=H(opp["revision"]),
                       json={"requirements": list(requirements)})
    assert made.status_code == code, made.text
    return made.json()


def _req(text, *skill_ids):
    return {"text": text, "kind": "must", "skill_ids": list(skill_ids)}


def _session(client):
    made = client.post(f"{W}/sessions", headers=H(), json={"title": "Kafka retries", "text": TRANSCRIPT})
    assert made.status_code == 200, made.text
    return made.json()


def _concept(client, session, skill_id, code=200):
    made = client.post(f"{W}/concepts", headers=H(), json={
        "name": "Idempotent consumer", "skill_id": skill_id, "session_id": session["id"],
        "source_start": 2, "source_end": 2, "quote": QUOTE})
    assert made.status_code == code, made.text
    return made.json()


def _snapshot():
    kinds = ("skill", "evidence", "opportunity", "concept")
    return {kind: sorted((r["id"], r["revision"]) for r in store.list_records(1, kind)) for kind in kinds}


def test_one_skill_per_normalised_name(client):
    assert skills.normalise("  kafka   STREAMING. ") == skills.normalise("Kafka-streaming!") == "kafka streaming"
    assert skills.normalise("Node.js") == skills.normalise("node js")
    assert len({skills.normalise(name) for name in ("C", "C++", "C#")}) == 3
    made = _skill(client, "Kafka streaming")
    assert made["data"] == {**made["data"], "name": "Kafka streaming", "key": "kafka streaming", "aliases": [],
                            "status": "confirmed", "origin": "owner", "actor": 1}
    assert "level" not in made["data"]
    again = _skill(client, "  kafka   STREAMING. ", 200)
    assert (again["id"], again["revision"]) == (made["id"], made["revision"])
    assert client.post(f"{W}/skills", headers=H(), json={"name": "!!!"}).status_code == 422
    assert client.post(f"{W}/skills", headers=H(), json={"name": "Kafka", "level": "expert"}).status_code == 422

    assert skills.find(1, "KAFKA streaming")["id"] == made["id"] and skills.find(1, "Kafka") is None
    assert skills.ensure(1, 1, "kafka streaming", "requirement")["id"] == made["id"]
    graph = skills.ensure(1, 1, "Graph databases", "requirement")
    assert (graph["data"]["status"], graph["data"]["origin"]) == ("proposed", "requirement")
    assert skills.ensure(1, 1, "graph DATABASES", "concept")["id"] == graph["id"]
    assert len(store.list_records(1, "skill")) == 2

    theirs = _skill(client, "Kafka streaming", user=2)
    assert theirs["id"] != made["id"] and skills.find(2, "kafka streaming")["id"] == theirs["id"]
    rows = _list(client)
    assert set(rows) == {made["id"], graph["id"]}
    assert rows[made["id"]]["usage"] == {"requirements": 0, "facts": 0, "concepts": 0}


def test_alias_cannot_collide(client):
    kafka, incident = _skill(client, "Kafka streaming"), _skill(client, "Incident reviews")
    url = f"{W}/skills/{incident['id']}"
    assert client.patch(url, headers=H(), json={"aliases": ["Postmortems"]}).status_code == 428
    assert client.patch(url, headers=H(99), json={"aliases": ["Postmortems"]}).status_code == 412
    clash = client.patch(url, headers=H(incident["revision"]), json={"aliases": ["Kafka-streaming"]})
    assert clash.status_code == 409 and "Kafka streaming" in clash.text
    assert client.patch(url, headers=H(incident["revision"]), json={"aliases": ["?!"]}).status_code == 422
    assert client.patch(url, headers=H(incident["revision"]), json={"level": "expert"}).status_code == 422
    assert store.get(1, "skill", incident["id"])["revision"] == incident["revision"]

    incident = client.patch(url, headers=H(incident["revision"]),
                            json={"aliases": ["Postmortems", "POSTMORTEMS", "incident reviews"]}).json()
    assert incident["data"]["aliases"] == ["Postmortems"]
    assert _skill(client, "postmortems", 200)["id"] == incident["id"]
    kafka_url = f"{W}/skills/{kafka['id']}"
    assert client.patch(kafka_url, headers=H(kafka["revision"]), json={"aliases": ["post-mortems"]}).status_code == 200
    kafka = store.get(1, "skill", kafka["id"])
    assert client.patch(kafka_url, headers=H(kafka["revision"]), json={"aliases": ["Postmortems"]}).status_code == 409
    assert client.patch(kafka_url, headers=H(kafka["revision"]), json={"name": "Incident Reviews"}).status_code == 409
    renamed = client.patch(kafka_url, headers=H(kafka["revision"]),
                           json={"name": "Event streaming", "status": "proposed"})
    assert renamed.status_code == 200 and renamed.json()["data"]["key"] == "event streaming"
    assert renamed.json()["data"]["status"] == "proposed" and renamed.headers["ETag"] == f'"{kafka["revision"] + 1}"'
    assert _skill(client, "Kafka streaming")["id"] not in (kafka["id"], incident["id"])


def test_merge_rewrites_references_and_is_owner_only(client):
    event, kafka = _skill(client, "Event streaming"), _skill(client, "Kafka streaming")
    fact = _fact(client, event["id"])
    role_a = _confirm(client, _opportunity(client), _req("Design Kafka pipelines", kafka["id"]))
    role_b = _opportunity(client)
    role_b = _confirm(client, role_b, _req("Event streaming at scale", event["id"]), _req("Relocate"))
    unconfirmed = _opportunity(client, _req("Event streaming", event["id"]))
    concept = _concept(client, _session(client), event["id"])
    theirs = _skill(client, "Robotics", user=2)
    url = f"{W}/skills/{event['id']}/merge"
    before = _snapshot()

    assert client.post(url, headers=_as(2, event["revision"]), json={"into_id": theirs["id"]}).status_code == 404
    refused = client.post(url, headers=H(event["revision"]), json={"into_id": theirs["id"]})
    assert refused.status_code == 422 and theirs["id"] in refused.text
    assert client.post(url, headers=H(), json={"into_id": kafka["id"]}).status_code == 428
    assert client.post(url, headers=H(event["revision"]), json={"into_id": event["id"]}).status_code == 422
    assert _snapshot() == before

    merged = client.post(url, headers=H(event["revision"]), json={"into_id": kafka["id"]})
    assert merged.status_code == 200, merged.text
    assert merged.json()["data"]["merged_into"] == kafka["id"] and merged.json()["data"]["merged_by"] == 1
    rows = _list(client)
    assert rows[event["id"]]["data"]["merged_into"] == kafka["id"]
    assert rows[kafka["id"]]["data"]["aliases"] == ["Event streaming"]
    assert rows[kafka["id"]]["usage"] == {"requirements": 2, "facts": 1, "concepts": 1}
    assert rows[event["id"]]["usage"] == {"requirements": 0, "facts": 0, "concepts": 0}
    assert _skill(client, "event streaming", 200)["id"] == kafka["id"]

    b = store.get(1, "opportunity", role_b["id"])["data"]
    assert [r["skill_ids"] for r in b["requirements"]] == [[kafka["id"]], []]
    assert b["confirmations"][-1]["requirements"][0]["skill_ids"] == [event["id"]]
    assert store.get(1, "concept", concept["id"])["data"]["skill_id"] == kafka["id"]
    after = store.get(1, "evidence", fact["id"])
    assert (after["revision"], after["data"]["fact_sha256"]) == (fact["revision"], fact["data"]["fact_sha256"])
    for unchanged in (role_a, unconfirmed):
        assert store.get(1, "opportunity", unchanged["id"])["revision"] == unchanged["revision"]

    event = store.get(1, "skill", event["id"])
    assert client.post(url, headers=H(event["revision"]), json={"into_id": kafka["id"]}).status_code == 409
    kafka = store.get(1, "skill", kafka["id"])
    assert client.post(f"{W}/skills/{kafka['id']}/merge", headers=H(kafka["revision"]),
                       json={"into_id": event["id"]}).status_code == 409
    assert client.patch(f"{W}/skills/{event['id']}", headers=H(event["revision"]),
                        json={"status": "confirmed"}).status_code == 409
    assert _fact(client, event["id"])["data"]["fact"]["skill_ids"] == [kafka["id"]]
    assert client.patch(f"{W}/skills/{kafka['id']}", headers=H(kafka["revision"]),
                        json={"aliases": []}).status_code == 200
    assert _skill(client, "Event streaming")["id"] not in (event["id"], kafka["id"])


def test_unknown_skill_id_is_422_on_new_writes(client):
    kafka, theirs = _skill(client, "Kafka streaming"), _skill(client, "Robotics", user=2)
    session = _session(client)
    before = _snapshot()
    for unknown in (MISSING, theirs["id"]):
        assert unknown in _fact(client, unknown, code=422)["detail"]
        assert unknown in _opportunity(client, _req("Kafka", unknown), code=422)["detail"]
        assert unknown in _concept(client, session, unknown, code=422)["detail"]
    assert "Kafka streaming" in _opportunity(client, _req("Kafka", "Kafka streaming"), code=422)["detail"]
    assert _snapshot() == before

    opp = _opportunity(client, _req("Kafka", kafka["id"], kafka["id"]), {"text": "Mentor"})
    assert [r["skill_ids"] for r in opp["data"]["proposed_requirements"]] == [[kafka["id"]], []]
    assert MISSING in _confirm(client, opp, _req("Kafka", MISSING), code=422)["detail"]
    assert store.get(1, "opportunity", opp["id"])["revision"] == opp["revision"]
    confirmed = _confirm(client, opp, _req("Kafka", kafka["id"]))
    assert confirmed["data"]["requirements"][0]["skill_ids"] == [kafka["id"]]
    assert _fact(client, kafka["id"])["data"]["fact"]["skill_ids"] == [kafka["id"]]
    assert _concept(client, session, kafka["id"])["data"]["skill_id"] == kafka["id"]


def test_old_free_text_still_reads(client):
    fact = _fact(client)
    legacy = store.update(1, "evidence", fact["id"], fact["revision"], {
        **fact["data"], "fact": {**fact["data"]["fact"], "skill_ids": ["kafka", "Python"]}})
    opp = _confirm(client, _opportunity(client), {"text": "Lead programs"})
    store.update(1, "opportunity", opp["id"], opp["revision"], {
        **opp["data"], "requirements": [{"index": 0, "text": "Lead programs", "quote": None}]})
    session = _session(client)
    free = _concept(client, session, "skill-idempotency")
    assert free["data"]["skill_id"] == "skill-idempotency" and "skill_text" not in free["data"]
    assert store.list_records(1, "skill") == []

    read = client.get(f"{W}/evidence/{fact['id']}", headers=H())
    assert read.status_code == 200 and read.json()["data"]["fact"]["skill_ids"] == ["kafka", "Python"]
    assert read.json()["revision"] == legacy["revision"]
    assert client.get(f"{W}/concepts/{free['id']}", headers=H()).json()["data"]["skill_id"] == "skill-idempotency"
    assert client.get(f"{W}/opportunities/{opp['id']}", headers=H()).status_code == 200
    assert _list(client) == {}

    typed = _fact(client, "Kafka streaming", "kafka-streaming")["data"]["fact"]
    made = skills.find(1, "kafka streaming")
    assert (made["data"]["status"], made["data"]["origin"]) == ("proposed", "owner")
    assert typed["skill_ids"] == [made["id"]] and typed["skill_text"] == {made["id"]: "Kafka streaming"}
    named = _concept(client, session, "KAFKA streaming")["data"]
    assert (named["skill_id"], named["skill_text"]) == (made["id"], "KAFKA streaming")
    assert _list(client)[made["id"]]["usage"] == {"requirements": 0, "facts": 1, "concepts": 1}


def test_migrate_skills_dry_run_writes_nothing_and_rerun_is_a_no_op(client, monkeypatch, capsys):
    session = _session(client)
    concept_new, concept_known = _concept(client, session, "Idempotency"), _concept(client, session, "KAFKA streaming")
    kafka = _skill(client, "Kafka streaming")
    fact = _fact(client)
    fact = store.update(1, "evidence", fact["id"], fact["revision"], {
        **fact["data"], "fact": {**fact["data"]["fact"],
                                 "skill_ids": ["kafka streaming", "Python", "python", MISSING]}})
    before, events = _snapshot(), len(store.events(1))

    monkeypatch.setattr(sys, "argv", ["forge", "migrate-skills", "--owner", "1", "--dry-run"])
    cli.main()
    dry = json.loads(capsys.readouterr().out)
    assert dry["dry_run"] is True
    assert sorted(c["name"] for c in dry["create"]) == ["Idempotency", "Python"]
    assert sorted((r["id"], r["skill_text"], r["skill_id"]) for r in dry["rewrite"]) == sorted([
        (concept_new["id"], "Idempotency", None), (concept_known["id"], "KAFKA streaming", kafka["id"])])
    assert sorted((m["skill_text"], m["skill_id"]) for m in dry["map"]) == [
        ("Python", None), ("kafka streaming", kafka["id"])]
    assert [(s["id"], s["value"]) for s in dry["skipped"]] == [(fact["id"], MISSING)]
    assert (_snapshot(), len(store.events(1))) == (before, events)

    done = skills.migrate(1)
    assert done["dry_run"] is False and len(done["create"]) == 2
    made = {r["data"]["key"]: r for r in store.list_records(1, "skill")}
    assert all(made[k]["data"]["status"] == "proposed" and made[k]["data"]["origin"] == "migration"
               for k in ("idempotency", "python"))
    moved = store.get(1, "concept", concept_new["id"])["data"]
    assert (moved["skill_id"], moved["skill_text"]) == (made["idempotency"]["id"], "Idempotency")
    assert store.get(1, "concept", concept_known["id"])["data"]["skill_id"] == kafka["id"]
    assert store.get(1, "evidence", fact["id"])["revision"] == fact["revision"]
    assert made["python"]["data"]["sources"] == [{"kind": "evidence", "id": fact["id"], "text": "Python"}]
    rows = _list(client)
    assert rows[made["python"]["id"]]["usage"]["facts"] == 1 and rows[kafka["id"]]["usage"] == {
        "requirements": 0, "facts": 1, "concepts": 1}

    settled, events = _snapshot(), len(store.events(1))
    again = skills.migrate(1)
    assert (again["create"], again["rewrite"], again["map"]) == ([], [], [])
    assert (_snapshot(), len(store.events(1))) == (settled, events)
