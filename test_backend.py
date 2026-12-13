import json
import unittest
from types import SimpleNamespace as N
from contextlib import contextmanager
from fastapi.testclient import TestClient
from backend import normalize, parse_messages, managed_research, ResearchError
from server import app, create_app

SAMPLE={'recommendations':[{'title':'Example lending service','category':'Borrow','cost':'Not confirmed','source_url':'https://example.org/','access_steps':['Ask provider']}], 'researched_at':'unverified model timestamp'}
class Tests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_messages(['Checking...', '```json\n'+json.dumps(SAMPLE)+'\n```'])['recommendations'][0]['title'],'Example lending service')
    def test_reject_invalid(self):
        with self.assertRaises(ResearchError): normalize({'issues':[]})
    def test_url(self):
        data={'recommendations':[{'title':'Example','source_url':'javascript:alert(1)','supporting_sources':['https://example.org','http://example.org']}]}
        self.assertIsNone(normalize(data)['recommendations'][0]['source_url'])
        self.assertEqual(normalize(data)['recommendations'][0]['supporting_sources'],['https://example.org'])
    def test_offline(self):
        c=TestClient(app)
        self.assertEqual(c.get('/api/status').json(),{'live_enabled':False})
        self.assertEqual(c.post('/api/search',json={'query':'projector','location':'Chicago'}).status_code,503)
        self.assertEqual(c.post('/api/import',json={'result':SAMPLE}).json()['mode'],'imported')
    def test_injected(self):
        c=TestClient(create_app(lambda q,l:SAMPLE))
        self.assertEqual(c.post('/api/search',json={'query':'projector','location':'Chicago'}).json()['mode'],'live')
    def test_stream(self):
        order=[]
        @contextmanager
        def stream(**kwargs):
            order.append('open')
            yield iter([N(type='agent.mcp_tool_use',id='tool1',name='tavily_search'),N(type='agent.mcp_tool_result',mcp_tool_use_id='tool1',is_error=False),N(type='agent.message',content=[N(type='text',text=json.dumps(SAMPLE))]),N(type='session.status_idle',stop_reason=N(type='end_turn'))])
        client=N(beta=N(sessions=N(create=lambda **kw:N(id='session'),events=N(stream=stream,send=lambda **kw:order.append('send')))))
        result=managed_research(client,'agent_demo','env_demo','vlt_demo','sample')
        self.assertEqual(order,['open','send']); self.assertEqual(result['tavily_results_confirmed'],1)
        self.assertNotEqual(result['researched_at'],SAMPLE['researched_at'])
    def test_invalid_id(self):
        with self.assertRaises(ResearchError):managed_research(None,'agent_demo','unspent-env','vlt_demo','sample')
if __name__=='__main__':unittest.main()
