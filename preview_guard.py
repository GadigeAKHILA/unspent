"""Credential-free request guard for the Unspent preview.
Limits are per process, not distributed or a provider spending cap.
"""
import asyncio
import json
import time
from collections import deque


class PreviewGuard:
    def __init__(self, app, *, per_client=10, global_limit=60,
                 window=60, concurrency=2, body_timeout=5):
        self.app = app
        self.per_client = per_client
        self.global_limit = global_limit
        self.window = window
        self.concurrency = concurrency
        self.body_timeout = body_timeout
        self.recent = deque()
        self.active = 0

    async def __call__(self, scope, receive, send):
        if (scope['type'] != 'http' or scope.get('method') != 'POST'
                or scope.get('path', '').rstrip('/') not in ('/api/search', '/api/import')):
            return await self.app(scope, receive, send)

        async def reject(status, detail, retry=False):
            headers = [(b'content-type', b'application/json'), (b'cache-control', b'no-store')]
            if retry:
                headers.append((b'retry-after', str(self.window).encode()))
            await send({'type': 'http.response.start', 'status': status, 'headers': headers})
            await send({'type': 'http.response.body', 'body': json.dumps({'detail': detail}).encode()})

        # Use the ASGI peer address; do not trust a client-supplied forwarded header.
        peer = (scope.get('client') or ('unknown', 0))[0]
        now = time.monotonic()
        while self.recent and self.recent[0][0] <= now - self.window:
            self.recent.popleft()
        if (len(self.recent) >= self.global_limit
                or sum(p == peer for _, p in self.recent) >= self.per_client):
            return await reject(429, 'Too many requests. Try again later.', True)
        self.recent.append((now, peer))
        if self.active >= self.concurrency:
            return await reject(429, 'The preview is busy. Try again later.', True)
        headers = dict(scope.get('headers', []))
        if headers.get(b'content-type', b'').split(b';', 1)[0].strip().lower() != b'application/json':
            return await reject(415, 'Send an application/json request.')
        limit = 8192 if scope['path'].rstrip('/') == '/api/search' else 262144
        if b'content-length' in headers:
            try:
                length = int(headers[b'content-length'])
                if length < 0:
                    raise ValueError
            except ValueError:
                return await reject(400, 'Invalid Content-Length.')
            if length > limit:
                return await reject(413, 'Request is too large.')

        self.active += 1
        try:
            body = bytearray()
            deadline = time.monotonic() + self.body_timeout
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return await reject(408, 'Request body timed out.')
                try:
                    message = await asyncio.wait_for(receive(), timeout=remaining)
                except asyncio.TimeoutError:
                    return await reject(408, 'Request body timed out.')
                if message['type'] == 'http.disconnect':
                    return
                chunk = message.get('body', b'')
                if len(body) + len(chunk) > limit:
                    return await reject(413, 'Request is too large.')
                body.extend(chunk)
                if not message.get('more_body', False):
                    break
            try:
                data = json.loads(body)
            except (ValueError, UnicodeError, RecursionError):
                return await reject(400, 'Invalid JSON request.')
            if not isinstance(data, dict):
                return await reject(422, 'Expected a JSON object.')
            if scope['path'].rstrip('/') == '/api/search':
                for key, maximum in [('query', 250), ('location', 120)]:
                    value = data.get(key)
                    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
                        return await reject(422, f'Enter a valid {key} (up to {maximum} characters).')
            elif not isinstance(data.get('result'), dict):
                return await reject(422, 'Expected a recommendation result object.')
            delivered = False

            async def replay():
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {'type': 'http.request', 'body': bytes(body), 'more_body': False}
                return await receive()

            async def no_cache(message):
                if message['type'] == 'http.response.start':
                    message = dict(message)
                    message['headers'] = [(k, v) for k, v in message.get('headers', [])
                                          if k.lower() != b'cache-control'] + [(b'cache-control', b'no-store')]
                await send(message)

            await self.app(scope, replay, no_cache)
        finally:
            self.active -= 1
