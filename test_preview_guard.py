import asyncio
import json
import unittest
from preview_guard import PreviewGuard


async def echo(scope, receive, send):
    request = await receive()
    await send({'type': 'http.response.start', 'status': 200, 'headers': []})
    await send({'type': 'http.response.body', 'body': request['body']})


async def call(app, data=None, *, path='/api/search', peer='test', raw=None,
               headers=None, chunks=None, delay=0):
    body = raw if raw is not None else json.dumps(data if data is not None else {'query':'projector','location':'Glenview'}).encode()
    scope = {'type':'http','method':'POST','path':path,'client':(peer,123),
             'headers':headers if headers is not None else [(b'content-type',b'application/json')]}
    parts = iter(chunks if chunks is not None else [body])
    sent = []
    pending = list(parts)
    async def receive():
        if delay:
            await asyncio.sleep(delay)
        if not pending:
            return {'type':'http.disconnect'}
        chunk = pending.pop(0)
        return {'type':'http.request','body':chunk,'more_body':bool(pending)}
    async def send(message):
        sent.append(message)
    await app(scope, receive, send)
    return sent[0]['status'], sent[-1]['body'], dict(sent[0]['headers'])


class GuardTests(unittest.IsolatedAsyncioTestCase):
    async def test_valid_search(self):
        status, body, headers = await call(PreviewGuard(echo))
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['location'], 'Glenview')
        self.assertEqual(headers[b'cache-control'], b'no-store')

    async def test_import(self):
        status, _, _ = await call(PreviewGuard(echo), {'result':{'recommendations':[]}}, path='/api/import')
        self.assertEqual(status, 200)

    async def test_invalid_inputs(self):
        for data in [{'query':' ','location':'Chicago'}, {'query':'x'*251,'location':'Chicago'}, {'query':42,'location':'Chicago'}, []]:
            self.assertEqual((await call(PreviewGuard(echo),data))[0],422)
        self.assertEqual((await call(PreviewGuard(echo),raw=b'{oops'))[0],400)

    async def test_content_type(self):
        self.assertEqual((await call(PreviewGuard(echo),headers=[]))[0],415)

    async def test_body_size(self):
        self.assertEqual((await call(PreviewGuard(echo),chunks=[b'x'*5000,b'x'*5000]))[0],413)
        self.assertEqual((await call(PreviewGuard(echo),headers=[(b'content-type',b'application/json'),(b'content-length',b'99999')]))[0],413)

    async def test_per_client(self):
        app=PreviewGuard(echo,per_client=1)
        self.assertEqual((await call(app))[0],200)
        status, _, headers = await call(app)
        self.assertEqual(status,429)
        self.assertIn(b'retry-after',headers)
        self.assertEqual((await call(app,peer='other'))[0],200)

    async def test_global_limit(self):
        app=PreviewGuard(echo,global_limit=2)
        for peer in ('a','b'):
            self.assertEqual((await call(app,peer=peer))[0],200)
        self.assertEqual((await call(app,peer='c'))[0],429)

    async def test_concurrency(self):
        started, release = asyncio.Event(), asyncio.Event()
        async def slow(scope,receive,send):
            started.set()
            await release.wait()
            await echo(scope,receive,send)
        app=PreviewGuard(slow,concurrency=1)
        first=asyncio.create_task(call(app))
        await started.wait()
        try:
            self.assertEqual((await call(app,peer='other'))[0],429)
        finally:
            release.set()
            self.assertEqual((await first)[0],200)
        self.assertEqual(app.active,0)

    async def test_body_timeout(self):
        app=PreviewGuard(echo,body_timeout=.01)
        self.assertEqual((await call(app,delay=.1))[0],408)
        self.assertEqual(app.active,0)

if __name__=='__main__':
    unittest.main()
