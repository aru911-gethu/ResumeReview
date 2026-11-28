"""Stage 4 guard: fact_sources and unverified_facts are pure and deterministic. Offline, no network."""

from forge_resume.guard import FactSources, fact_sources, unverified_facts
from forge_resume.profile import Basics, Experience, Profile


def _profile():
    return Profile(
        basics=Basics(name="Jane Doe", headline="Backend engineer"),
        experience=[
            Experience(
                role="Engineer",
                company="Acme",
                start_date="2021-03",
                bullets=["Cut costs by 12% across 4,000 users"],
            )
        ],
        skills=["Python"],
    )


def _src():
    return fact_sources(_profile())


def test_fact_sources_numbers_and_words():
    sources = _src()
    assert {"12", "4000"} <= sources.numbers
    assert "2021" not in sources.numbers  # start_date is not a fact source
    assert {"acme", "python", "jane"} <= sources.words
    jd = fact_sources(_profile(), "Need 5+ years, 3.0 GPA")
    assert {"5", "3"} <= jd.numbers
    assert "c++" in fact_sources(Profile(skills=["C++"])).words
    norm = fact_sources(Profile(), "53% 4,000 12 2021")
    assert {"53", "4000", "12", "2021"} <= norm.numbers


def test_invented_percentage_flagged():
    assert unverified_facts("Grew revenue 53% at Acme.", _src()) == ["53%"]


def test_made_up_company_mid_sentence_flagged():
    assert unverified_facts("Worked with Globex on delivery.", _src()) == ["Globex"]


def test_profile_number_and_skill_pass():
    assert unverified_facts("Supported 4,000 users with Python and cut costs 12%.", _src()) == []


def test_credential_flagged_when_unsupported():
    assert unverified_facts("I am certified in Scrum.", _src()) == ["certified", "Scrum"]


def test_credential_passes_when_in_facts():
    profile = Profile(facts=["Certified Scrum Master"])
    result = unverified_facts("I am certified in Scrum.", fact_sources(profile))
    assert "certified" not in result
    assert "Scrum" not in result


def test_sentence_initial_capitals_months_weekdays_not_flagged():
    assert unverified_facts("Delivered in March on Monday.", _src()) == []
    assert unverified_facts("Led the team. Built tools!", _src()) == []


def test_bullet_markers_start_sentences():
    assert unverified_facts("- Led migration\n* Built tools", _src()) == []


def test_acronym_flagged_even_at_sentence_start():
    assert unverified_facts("AWS experience.", _src()) == ["AWS"]


def test_acronym_passes_when_in_jd():
    sources = fact_sources(_profile(), "Must know AWS")
    assert unverified_facts("AWS experience.", sources) == []


def test_duplicates_flagged_once_in_order():
    text = "Grew 53% and 53% with Globex, then Globex and 99%."
    assert unverified_facts(text, _src()) == ["53%", "Globex", "99%"]


def test_deterministic():
    text = "Grew 53% with Globex, certified in AWS."
    sources = _src()
    assert unverified_facts(text, sources) == unverified_facts(text, sources)


def test_empty_text_returns_empty():
    assert unverified_facts("", _src()) == []


def test_empty_sources_flag_everything_checkable():
    empty = FactSources(words=set(), numbers=set())
    assert unverified_facts("Grew 53%.", empty) == ["53%"]
