"""Unspent research contract and Managed Agents adapter.
Live service wiring is for an eligible, authorized operator; no credentials are stored here.
"""
import json
from datetime import datetime, timezone
from urllib.parse import urlsplit

class ResearchError(Exception):
    pass

def safe_url(value):
    if not isinstance(value, str):
        return None
    try:
        p = urlsplit(value)
        if p.scheme == 'https' and p.hostname and not p.username and not p.password:
            return value
    except ValueError:
        pass
    return None

def text(value):
    if value is None:
        return ''
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)

def strings(value):
    if isinstance(value, list):
        return [text(x)[:2000] for x in value[:20] if x is not None]
    return [text(value)[:2000]] if value else []

def normalize(data):
    if not isinstance(data, dict) or not isinstance(data.get('recommendations'), list):
        raise ResearchError('Expected an object containing a recommendations array.')
    if data.get('error'):
        raise ResearchError('The agent reported an incomplete research request.')
    out = []
    for r in data['recommendations'][:30]:
        if not isinstance(r, dict) or not text(r.get('title')).strip():
            raise ResearchError('A recommendation is missing its title.')
        item = {k:text(r.get(k))[:3000] for k in ('title','category','provider','description','location','cost','eligibility','availability_status')}
        item['source_url'] = safe_url(r.get('source_url'))
        item['supporting_sources'] = [url for v in strings(r.get('supporting_sources')) if (url:=safe_url(v))]
        for k in ('restrictions','access_steps','unverified_information','hidden_fees'):
            item[k] = strings(r.get(k))
        out.append(item)
    return {'summary':text(data.get('summary'))[:4000], 'recommendations':out,
            'follow_up_questions':strings(data.get('follow_up_questions')),
            'agent_reported_timestamp': text(
                data.get(
                    'agent_reported_timestamp',
                    data.get('researched_at')
            )
        )[:100]}

def parse_messages(messages):
    for raw in reversed(messages):
        s=raw.strip()
        if s.startswith('```') and s.endswith('```'):
            s=s[3:-3].strip()
            if s.startswith('json'): s=s[4:].strip()
        try:
            return normalize(json.loads(s))
        except (ValueError, ResearchError):
            continue
    raise ResearchError('Agent did not return a complete recommendation JSON object.')

def managed_research(client, agent_id, environment_id, vault_id, prompt):
    """Accept a client already configured by an authorized operator. No login or key handling."""
    for value,prefix in [(agent_id,'agent_'),(environment_id,'env_'),(vault_id,'vlt_')]:
        if not isinstance(value,str) or not value.startswith(prefix) or len(value)<=len(prefix):
            raise ResearchError('Invalid resource identifier format; use the actual Console ID, not a name.')
    messages=[]; complete=False; tavily_calls=set(); successful=set()
    try:
        session=client.beta.sessions.create(agent={'type':'agent','id':agent_id},environment_id=environment_id,vault_ids=[vault_id])
        with client.beta.sessions.events.stream(session_id=session.id) as stream:
            client.beta.sessions.events.send(session_id=session.id,events=[{'type':'user.message','content':[{'type':'text','text':prompt}]}])
            for event in stream:
                kind=event.type
                if kind=='agent.message':
                    messages.append(''.join(b.text for b in event.content if b.type=='text'))
                elif kind=='agent.mcp_tool_use':
                    name=' '.join(str(getattr(event,k,'')) for k in ('name','server_name','mcp_server_name','tool_name'))
                    if 'tavily' in name.lower(): tavily_calls.add(event.id)
                elif kind=='agent.mcp_tool_result':
                    ident=getattr(event,'mcp_tool_use_id',None)
                    if ident in tavily_calls and getattr(event,'is_error',None) is False: successful.add(ident)
                elif kind in ('session.error','session.status_terminated'):
                    raise ResearchError('Research session failed or terminated.')
                elif kind=='session.status_idle':
                    reason=getattr(event,'stop_reason',None)
                    if getattr(reason,'type',None) not in (None,'end_turn'):
                        raise ResearchError('The session paused before completing research.')
                    if messages:
                        complete=True; break
    except ResearchError:
        raise
    except Exception as e:
        status=getattr(e,'status_code',None)
        raise ResearchError(f'Research service request failed ({status or type(e).__name__}).') from None
    if not complete:
        raise ResearchError('The stream ended before a complete answer was returned.')
    if not successful:
        raise ResearchError('A successful Tavily result could not be confirmed from the event stream.')
    result=parse_messages(messages)
    result['researched_at']=datetime.now(timezone.utc).isoformat()
    result['tavily_results_confirmed']=len(successful)
    return result
