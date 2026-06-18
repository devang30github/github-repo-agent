"""
main.py — FastAPI server

Routes:
  GET  /          → serves the frontend HTML
  POST /analyze   → accepts a GitHub URL, runs the agent, returns the report
  GET  /health    → simple health check
"""

import os
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from dotenv import load_dotenv

# Load .env file if it exists (for local dev; in Codespaces use Secrets)
load_dotenv()

from agent import analyze_repository

app = FastAPI(
    title="GitHub Repository Analysis Agent",
    description="Paste any public GitHub URL and get an AI-generated analysis report.",
    version="1.0.0",
)

# ── Request/Response schemas ──────────────────────────────────────────────────

class AnalyzeRequest(BaseModel):
    url: str  # e.g. "https://github.com/owner/repo"

class AnalyzeResponse(BaseModel):
    owner: str
    repo: str
    full_name: str
    description: str
    stars: int
    forks: int
    language: str
    avatar_url: str
    html_url: str
    report: str  # Full markdown report from Claude

# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/health")
def health():
    """Simple liveness check."""
    return {"status": "ok"}


@app.post("/analyze", response_model=AnalyzeResponse)
async def analyze(req: AnalyzeRequest):
    """
    Main endpoint. Accepts a GitHub URL and returns the full analysis.
    
    Flow:
      1. Validate the URL looks like a GitHub URL
      2. Call agent.analyze_repository() which fetches data + calls Claude
      3. Return structured JSON
    """
    url = req.url.strip()
    if not url:
        raise HTTPException(status_code=400, detail="URL cannot be empty.")
    if "github.com" not in url:
        raise HTTPException(status_code=400, detail="Please provide a GitHub URL (github.com).")

    try:
        result = await analyze_repository(url)
        return result
    except ValueError as e:
        # Known errors: bad URL format, repo not found
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        # Unexpected errors
        raise HTTPException(status_code=500, detail=f"Analysis failed: {str(e)}")


@app.get("/", response_class=HTMLResponse)
def serve_frontend():
    """Serve the frontend HTML file."""
    html_path = Path(__file__).parent / "static" / "index.html"
    if not html_path.exists():
        return HTMLResponse("<h1>Frontend not found. Check static/index.html</h1>", status_code=404)
    return HTMLResponse(html_path.read_text(encoding="utf-8"))


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    # host="0.0.0.0" is required for Codespaces port forwarding to work
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
