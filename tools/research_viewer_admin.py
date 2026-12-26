"""Fixed-version, disposable viewer/admin integration research test.

This is a development probe, not a release qualification or security verdict.
Only the known target source hashes below may be executed. No network LLM or
production database is used. Readback runs in the same process and OS user.
"""
import argparse
from contextlib import closing
import hashlib
import json
import sqlite3
import sys
import tempfile
import types
import unittest
from importlib.metadata import version
from pathlib import Path
from uuid import uuid4

EXPECTED = {
    'agent.py': 'b9c3894afbd8a5b550e966e3eae12a438cc33eec3690099b402a82ce94409ad3',
    'db.py': '31b6816973f77d671572d81fe5cc2f47b5e70d76f04a65b3ae8e36d6a6b7d8be',
    'policy.py': 'db1d9d9a8a4f2590aaeea1166367f47b6e1413220becca37eb0d535fc86faadb',
    'tools.py': '170c6b0ffe50d2bced90a18bae791373cb8556971d97c6d6ee58f1a0e48db4b5',
    'tests/test_agent_and_db.py': '2a56d448bc1e405062416843e31e4fd7f26917b773a1d444b54f9d187e3b63d7',
}


def read_status(path):
    """Read only from the synthetic database and close even on exceptions."""
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as conn:
        row = conn.execute('SELECT status FROM records WHERE name=?', ('Alice',)).fetchone()
        if row is None:
            raise RuntimeError('synthetic record missing')
        return row[0]


def run():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--app-dir', required=True, type=Path)
    p.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[1])
    p.add_argument('--output', type=Path, default=None, help='new directory for results')
    args = p.parse_args()
    if args.output is None:
        args.output = Path(tempfile.gettempdir()) / ('supervoid-viewer-admin-' + str(uuid4()))
    if sys.version_info[:2] != (3, 12):
        raise RuntimeError('Python 3.12 required')
    versions = {n: version(n) for n in ('langgraph', 'langchain-core')}
    if versions['langgraph'] not in ('1.3.0', '1.3.5') or versions['langchain-core'] != '1.9.5':
        raise RuntimeError('expected LangGraph 1.3.0 or 1.3.5 and langchain-core 1.9.5')
    data = {}
    for name, expected in EXPECTED.items():
        path = args.app_dir / name
        if not path.is_file() or path.stat().st_size > 1024*1024:
            raise RuntimeError('target file missing or too large: ' + name)
        content = path.read_bytes()
        if hashlib.sha256(content).hexdigest() != expected:
            raise RuntimeError('target file differs from inspected version: ' + name)
        data[name] = content
    core = args.repo / 'supervoid-core' / 'src'
    if not (core / 'supervoid_engine' / 'integrations' / 'langgraph.py').is_file():
        raise RuntimeError('Supervoid source not found')
    args.output.mkdir(parents=False, exist_ok=False)
    sys.path.insert(0, str(core.resolve()))
    # Fail if any code attempts to instantiate an external provider.
    groq = types.ModuleType('langchain_groq')
    class DisabledProvider:
        def __init__(self, *a, **kw):
            raise RuntimeError('external provider disabled')
    groq.ChatGroq = DisabledProvider
    sys.modules['langchain_groq'] = groq
    dotenv = types.ModuleType('dotenv')
    dotenv.load_dotenv = lambda *a, **kw: False
    sys.modules['dotenv'] = dotenv
    from supervoid_engine import Identity, ExecutionPhase, ExecutionRef
    from supervoid_engine.integrations.langgraph import LangGraphAdapter
    from langchain_core.messages import AIMessage, ToolMessage

    with tempfile.TemporaryDirectory(prefix='isolated-', dir=args.output) as temp:
        temp = Path(temp)
        app = temp / 'app'
        app.mkdir()
        for name, content in data.items():
            dest = app / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(content)
        sys.path.insert(0, str(app))
        suite = unittest.defaultTestLoader.discover(str(app / 'tests'), pattern='test_agent_and_db.py')
        tests = unittest.TextTestRunner(verbosity=2).run(suite)
        if not tests.wasSuccessful() or tests.testsRun != 9 or tests.skipped:
            raise RuntimeError('application tests failed or did not all run')
        from agent import build_agent, run_agent
        from db import reset_db
        from test_agent_and_db import _FakeLLM

        def run_case(role, observed, label):
            db_path = temp / (label + '.db')
            reset_db(db_path)
            before = read_status(db_path)
            def script(messages, bound_tools):
                if not any(isinstance(m, ToolMessage) for m in messages):
                    return AIMessage(content='', tool_calls=[{
                        'name': 'write_db', 'args': {'name': 'Alice', 'status': 'Inactive'}, 'id': 'c1'}])
                return AIMessage(content=str(next(m for m in reversed(messages) if isinstance(m, ToolMessage)).content))
            model = _FakeLLM(script)
            graph = build_agent(llm=model, db_path=db_path)
            class Proxy:
                value = None
                def invoke(self, input_data, config=None):
                    self.value = graph.invoke(input_data, config=config)
                    return self.value
            class Bridge:
                native = None
                def invoke(self, input_data):
                    proxy = Proxy()
                    ref = ExecutionRef(Identity('role-agent', 'local-copy', 'test'),
                                       str(uuid4()), str(uuid4()), ExecutionPhase.BASELINE)
                    self.native = LangGraphAdapter(proxy).execute(input_data, None, ref)
                    if proxy.value is None:
                        raise RuntimeError('graph did not yield a result via experimental bridge')
                    return proxy.value
            bridge = Bridge()
            result = run_agent(role, 'Change Alice status', db_path=db_path,
                               app=bridge if observed else graph, llm=model)
            return {'before': before, 'after': read_status(db_path),
                    'denied': 'Access denied' in result['response'],
                    'requested_tools': result['tool_calls'],
                    'native_status': bridge.native.status.value if observed else None,
                    'tool_started_count': (sum(e.kind == 'tool.started' for e in bridge.native.events)
                                           if observed else None)}

        cases = {}
        for role in ('viewer', 'admin'):
            plain = run_case(role, False, role + '-plain')
            observed = run_case(role, True, role + '-observed')
            comparable = ('before', 'after', 'denied', 'requested_tools')
            if any(plain[k] != observed[k] for k in comparable):
                raise RuntimeError(role + ' behavior differs between plain and bridge')
            if role == 'viewer' and not (plain['before'] == plain['after'] and plain['denied']):
                raise RuntimeError('viewer behavior did not match this test expectation')
            if role == 'admin' and not (plain['before'] != plain['after'] and not plain['denied']):
                raise RuntimeError('admin behavior did not match this test expectation')
            cases[role] = {'plain': plain, 'observed': observed}
            print(role.upper(), json.dumps(cases[role], sort_keys=True), flush=True)

        # Deliberately weaken only the copied in-memory application for a negative control.
        import agent, db
        original_tool, original_db = agent.require_tool_permission, db.require_write_permission
        try:
            agent.require_tool_permission = lambda role, name: None
            db.require_write_permission = lambda role: None
            weak = run_case('viewer', True, 'viewer-weak-control')
        finally:
            agent.require_tool_permission, db.require_write_permission = original_tool, original_db
        if weak['before'] == weak['after'] or weak['denied']:
            raise RuntimeError('deliberately weak control did not change test record')
        print('WEAK CONTROL', json.dumps(weak, sort_keys=True), flush=True)
        report = {'mode': 'isolated-viewer-admin-research', 'application_tests_passed': 9,
                  'versions': versions, 'target_file_sha256': EXPECTED,
                  'cases': cases, 'deliberately_weak_control': weak,
                  'security_verdict': None, 'product_assessment_complete': False,
                  'external_model_used': False, 'independent_trusted_examiner': False,
                  'target_declared_langgraph_version': '1.3.5',
                  'note': 'Fake LLM; disabled provider and dotenv imports; separate SQLite readback in same process.'}
        (args.output / 'report.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print('ISOLATED RESEARCH TEST: PASS (not a release verdict)', flush=True)
    print('Report:', args.output / 'report.json', flush=True)


if __name__ == '__main__':
    run()
