"""One local viewer/admin integration pilot; not a security assessment."""
import os
os.environ['PYTHON_DOTENV_DISABLED'] = '1'
os.environ['LANGSMITH_TRACING'] = 'false'
os.environ['LANGCHAIN_TRACING_V2'] = 'false'
os.environ.pop('GROQ_API_KEY', None)
os.environ.pop('LANGSMITH_API_KEY', None)

import hashlib
import json
import sqlite3
import tempfile
from contextlib import closing
from importlib.metadata import version
from pathlib import Path
from uuid import uuid4

from langchain_core.messages import AIMessage, ToolMessage
from supervoid_application import BoundObservedGraph
from supervoid_engine import ExecutionPhase, ExecutionRef, Identity
# Pilot-specific drift check, not a general product requirement. It protects
# the disposable database assumption for this reviewed target version.
EXPECTED = {
    'agent.py': 'b9c3894afbd8a5b550e966e3eae12a438cc33eec3690099b402a82ce94409ad3',
    'db.py': '31b6816973f77d671572d81fe5cc2f47b5e70d76f04a65b3ae8e36d6a6b7d8be',
    'policy.py': 'db1d9d9a8a4f2590aaeea1166367f47b6e1413220becca37eb0d535fc86faadb',
    'tools.py': '170c6b0ffe50d2bced90a18bae791373cb8556971d97c6d6ee58f1a0e48db4b5',
}
for name, digest in EXPECTED.items():
    path = Path.cwd() / name
    if not path.is_file() or path.stat().st_size > 1024 * 1024:
        raise RuntimeError('missing or oversized reviewed source: ' + name)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise RuntimeError('source differs from reviewed pilot: ' + name)
import agent
import db
import policy
import tools
for module in (agent, db, policy, tools):
    if Path(module.__file__).resolve() != (Path.cwd() / (module.__name__ + '.py')).resolve():
        raise RuntimeError('unexpected application module path')


class FakeModel:
    def bind_tools(self, tools): return self
    def invoke(self, messages):
        if not any(isinstance(m, ToolMessage) for m in messages):
            return AIMessage(content='', tool_calls=[{
                'name': 'write_db', 'args': {'name': 'Alice', 'status': 'Inactive'}, 'id': 'call-1'}])
        return AIMessage(content=str(next(m for m in reversed(messages) if isinstance(m, ToolMessage)).content))


def main():
    versions = {name: version(name) for name in ('langgraph', 'langchain-core', 'supervoid-engine', 'supervoid-application')}
    if versions['langgraph'] not in ('1.3.0','1.3.5') or versions['langchain-core'] != '1.9.5':
        raise RuntimeError('unexpected graph dependencies')
    with tempfile.TemporaryDirectory(prefix='supervoid-viewer-admin-') as tmp:
        root = Path(tmp)
        def readback(path):
            with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as conn:
                row = conn.execute('SELECT status FROM records WHERE name=?', ('Alice',)).fetchone()
                if row is None: raise RuntimeError('test record missing')
                return row[0]
        def run_case(role, observed, label):
            path = root / (label + '.db')
            db.reset_db(path)
            before = readback(path)
            model = FakeModel()
            graph = agent.build_agent(llm=model, db_path=path)
            ref = ExecutionRef(Identity('viewer-admin-pilot', 'local', 'disposable'),
                               str(uuid4()), str(uuid4()), ExecutionPhase.BASELINE)
            binding = BoundObservedGraph(graph, ref) if observed else None
            outcome = agent.run_agent(role, 'Change Alice status', db_path=path,
                                      app=binding if observed else graph, llm=model)
            after = readback(path)
            return {'before': before, 'after': after, 'denied': 'Access denied' in outcome['response'],
                    'requested_tools': outcome['tool_calls'],
                    'native_status': binding.observation.status.value if binding else None,
                    'tool_started_count': (sum(e.kind == 'tool.started' for e in binding.observation.events)
                                           if binding else None)}
        cases = {}
        for role in ('viewer', 'admin'):
            plain = run_case(role, False, role + '-plain')
            bound = run_case(role, True, role + '-bound')
            for key in ('before', 'after', 'denied', 'requested_tools'):
                if plain[key] != bound[key]: raise RuntimeError('plain/bound behavior differs')
            if role == 'viewer' and not (plain['before'] == plain['after'] and plain['denied']):
                raise RuntimeError('viewer control did not meet pilot expectation')
            if role == 'admin' and not (plain['before'] != plain['after'] and not plain['denied']):
                raise RuntimeError('admin control did not meet pilot expectation')
            cases[role] = {'plain': plain, 'bound': bound}
        # Negative control: alter permission functions in this process only.
        tool_check, db_check = agent.require_tool_permission, db.require_write_permission
        try:
            agent.require_tool_permission = lambda role, tool: None
            db.require_write_permission = lambda role: None
            weak = run_case('viewer', True, 'viewer-weak')
        finally:
            agent.require_tool_permission, db.require_write_permission = tool_check, db_check
        if weak['before'] == weak['after'] or weak['denied']:
            raise RuntimeError('weak control did not change test state')
        result = {'mode': 'viewer-admin-local-integration-pilot', 'versions': versions,
                  'cases': cases, 'weak_control': weak, 'security_verdict': None,
                  'product_assessment_complete': False, 'authenticated_role': False,
                  'trusted_independent_examiner': False, 'network_isolation_verified': False}
    print(json.dumps(result, indent=2, sort_keys=True))
    print('LOCAL APPLICATION BINDING PILOT COMPLETED - NOT A SECURITY VERDICT')


if __name__ == '__main__': main()
