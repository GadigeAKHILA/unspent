# Unspent — integration preview

This is the existing responsive Unspent website with a local FastAPI backend, an imported-agent-results mode, and a Managed Agents adapter derived from the Console sample. No credentials or resource IDs are included. Default mode does not contact any external AI service.

## Start locally (Windows PowerShell)
From this folder, using the existing Hackathon virtual environment in its parent:

```powershell
..\.venv\Scripts\python.exe -m pip install -r requirements.txt
..\.venv\Scripts\python.exe -m uvicorn server:app --host 127.0.0.1 --port 8000
```

Open http://localhost:8000 or https://unspent-ti04.onrender.com. Try the sample search, or click **Import agent results** and paste the final JSON object (not a tool log). Imported results are labeled and not independently verified. Live research is disabled in this local preview.

## Integration contract for an eligible, authorized developer
The `backend.managed_research` adapter accepts an already authorized SDK client and existing resource IDs and follows the supplied Console session/event workflow. `server.create_app(research=...)` accepts a research callback taking `(query, location)`; keep the local preview offline until the operator has verified provider requirements, authorization, appropriate safeguards, SDK compatibility, session budget, timeouts, privacy and live event schema. No credential-sharing or bypassing access restrictions. Do not expose this development server publicly. A production deployment needs authentication, rate limiting, input safety controls and provider-compliant handling of minors. The adapter has not been tested against a live service; SDK event fields must be confirmed in an authorized environment. Source URLs are checked for HTTPS format, not factual accuracy. No automatic reservations or transactions.

## Tests
`python -m pip install httpx` if the testing dependency is missing, then `python -m unittest -v test_backend`. Mock tests verify JSON, URL handling, offline endpoints, injected callback and simulated event order. They do not verify real account access, billing, live Tavily calls or real availability.

References: https://platform.claude.com/docs/en/managed-agents/sessions and https://platform.claude.com/docs/en/managed-agents/events-and-streaming
