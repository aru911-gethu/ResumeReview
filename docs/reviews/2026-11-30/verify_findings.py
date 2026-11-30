"""Offline stdlib-only probes of selected repository functions. No app deps or model calls.
Uses minimal import/model stubs and AST-selected real source; not a replacement for pytest.
All generated data is synthetic and kept in a temporary directory, then cleaned.
"""
import ast
import json
import pathlib
import runpy
import sqlite3
import sys
import tempfile
import types
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE / 'source'
SRC = ROOT / 'src' / 'forge_resume'
results = {}
package = types.ModuleType('forge_resume')
package.__path__ = [str(SRC)]
sys.modules['forge_resume'] = package
profile_stub = types.ModuleType('forge_resume.profile')
profile_stub.Profile = object
profile_stub.Basics = object
sys.modules['forge_resume.profile'] = profile_stub
ns = types.SimpleNamespace
profile = ns(basics=ns(name='Synthetic Candidate', headline='Program Manager'), experience=[ns(role='Program Manager', company='ExampleCo', bullets=['Supported a team that reduced defects by 27%.', 'Processed 55 million records cumulatively since 2022.'])], projects=[], skills=[], facts=[])
guard = runpy.run_path(str(SRC / 'guard.py'))
sources = guard['fact_sources'](profile)
claims = ['Led a team that reduced defects by 55%.', 'Processed 55 million records annually.']
results['guard_context_false_negatives'] = {text: guard['unverified_facts'](text, sources) for text in claims}
assert all(v == [] for v in results['guard_context_false_negatives'].values())

pydantic_stub = types.ModuleType('pydantic')
pydantic_stub.BaseModel = object
sys.modules['pydantic'] = pydantic_stub
llm_stub = types.ModuleType('forge_resume.llm')
llm_stub.call_json = lambda *args: ns(versions=['Saved $999M and owned global P&L.'])
sys.modules['forge_resume.llm'] = llm_stub
package.llm = llm_stub
config_stub = types.ModuleType('forge_resume.config')
config_stub.settings = ns()
sys.modules['forge_resume.config'] = config_stub
review = runpy.run_path(str(SRC / 'reviews.py'))
review_doc = {'job': {'company': 'ExampleCo', 'title': 'PM'}, 'review': {'items': [{'b': 'Supported an internal process.', 'a': 'Improved an internal process.'}]}}
results['review_unverified_model_output_returned'] = review['suggest_versions'](review_doc, 0, 'more')
assert '$999M' in results['review_unverified_model_output_returned'][0]

tailor_stub = types.ModuleType('forge_resume.tailor')
tailor_stub.Unit = object
sys.modules['forge_resume.tailor'] = tailor_stub
finalize = runpy.run_path(str(SRC / 'finalize.py'))
with tempfile.TemporaryDirectory(prefix='resume-review-probes-', dir=HERE) as td:
    temp = pathlib.Path(td)
    units = [ns(id='summary', label='Summary', text='Synthetic summary.'), ns(id='exp-0', label='Program Manager, ExampleCo', text='- Synthetic experience.'), ns(id='proj-0', label='Demo project', text='- Synthetic project.'), ns(id='skills', label='Skills', text='Synthetic skills')]
    path = finalize['build_docx'](units, ns(name='Synthetic Candidate', email='example@example.invalid', headline='Program Manager'), temp / 'normal.docx')
    with zipfile.ZipFile(path) as z:
        text = z.read('word/document.xml').decode()
    results['docx_no_employment_dates'] = {'start_date_present': '2021-03' in text, 'end_date_present': '2026-11' in text, 'format_report': finalize['format_report'](path)}
    units[0].text = 'Long synthetic text. ' * 5000
    long_path = finalize['build_docx'](units, ns(name='Synthetic Candidate', email='', headline=''), temp / 'long.docx')
    results['format_guard_no_length_warning'] = {'words': len(units[0].text.split()), 'warnings': finalize['format_report'](long_path)}
    assert results['format_guard_no_length_warning']['warnings'] == []
    settings = ns(data_dir=temp)
    settings.ensure_dirs = lambda: settings.data_dir.mkdir(parents=True, exist_ok=True)
    old_db = temp / 'forge.db'
    from contextlib import closing
    with closing(sqlite3.connect(old_db)) as conn:
        conn.execute('CREATE TABLE profile (id INTEGER PRIMARY KEY CHECK (id = 1), data TEXT NOT NULL)')
        conn.execute('INSERT INTO profile VALUES (1, ?)', (json.dumps({'basics': {'name': 'Legacy Synthetic Candidate'}}),))
        conn.commit()
    tree = ast.parse((SRC / 'profile.py').read_text(encoding='utf-8'))
    selected = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in ['db_path', 'init_db', 'load_profile']]
    from contextlib import closing
    env = {'Path': pathlib.Path, 'settings': settings, 'sqlite3': sqlite3, 'closing': closing, 'Profile': object}
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(SRC / 'profile.py'), 'exec'), env)
    loaded = env['load_profile'](1)
    with closing(sqlite3.connect(old_db)) as conn:
        retained = conn.execute('SELECT COUNT(*) FROM profile').fetchone()[0]
    results['legacy_single_user_profile_migration'] = {'loaded_profile': loaded, 'old_row_retained': retained}
    assert loaded is None

scoring_tree = ast.parse((SRC / 'scoring.py').read_text(encoding='utf-8'))
selected = [n for n in scoring_tree.body if (isinstance(n, ast.Assign) and all(isinstance(t, ast.Name) and t.id.isupper() for t in n.targets) and not any(isinstance(x, ast.Call) for x in ast.walk(n))) or (isinstance(n, ast.FunctionDef) and n.name in ['_covered_weight', '_missed_weight', 'fit_percent'])]
env = {'Answers': object, 'Requirement': object}
exec(compile(ast.Module(body=selected, type_ignores=[]), str(SRC / 'scoring.py'), 'exec'), env)
answers = ns(requirements=[ns(n=1, covered=True, evidence='')], work=3, education=3, seniority_fit='match', location_fit='yes')
results['score_accepts_covered_without_evidence'] = env['fit_percent'](answers, [ns(n=1, kind='must')])
assert results['score_accepts_covered_without_evidence'] == 100

results['limitations'] = ['Minimal import/model stubs used; probes verify selected function behavior only.', 'No pytest, frontend build, browser, live LLM, container, or production checks performed.', 'Employment dates omitted confirmed by input shape/source; no renderer pagination inspected.']
text = json.dumps(results, indent=2)
(HERE / 'verification-results.json').write_text(text + chr(10), encoding='utf-8')
print(text)
