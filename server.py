"""Local demo server. Optional research callback must be wired by an authorized operator."""
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from backend import normalize, ResearchError

class SearchRequest(BaseModel):
    query: str = Field(min_length=1,max_length=250)
    location: str = Field(min_length=1,max_length=120)

class ImportRequest(BaseModel):
    result: dict

def create_app(research=None):
    app=FastAPI(title='Unspent')
    from preview_guard import PreviewGuard
    app.add_middleware(PreviewGuard)
    @app.get('/')
    def index():
        return FileResponse(Path(__file__).with_name('index.html'))
    @app.get('/api/status')
    def status():
        return {'live_enabled':research is not None}
    @app.post('/api/import')
    def imported(body:ImportRequest):
        try:
            return {**normalize(body.result),'mode':'imported'}
        except ResearchError as e:
            raise HTTPException(422,str(e)) from None
    @app.post('/api/search')
    def search(body:SearchRequest):
        if research is None:
            raise HTTPException(503,'Live research is not configured.')
        if not body.query.strip() or not body.location.strip():
            raise HTTPException(422,'Enter a need and location.')
        try:
            result=research(body.query,body.location)
            return {**normalize(result),'mode':'live','researched_at':result.get('researched_at'),'tavily_results_confirmed':result.get('tavily_results_confirmed',0)}
        except ResearchError as e:
            raise HTTPException(502,str(e)) from None
        except Exception:
            raise HTTPException(502,'Research failed. Please try again later.') from None
    return app

def build_live_app(client, agent_id, environment_id, vault_id):
    from backend import managed_research

    def research(query, location):
        prompt = (
            f"User's need: {query}\n"
            f"Location: {location}\n"
            "Research relevant alternatives using Tavily. "
            "Include costs, eligibility, restrictions, "
            "official sources and access instructions. "
            "Return valid recommendation JSON."
        )

        return managed_research(
            client,
            agent_id,
            environment_id,
            vault_id,
            prompt
        )

    return create_app(research=research)


app=create_app()
