# GitHub Repository Analysis Agent

Paste any public GitHub URL → get a professional AI-generated analysis report.

Built with **FastAPI** + **Claude AI** (Anthropic) + vanilla JS. Runs entirely in **GitHub Codespaces** — no local Python install needed.

## What it does

1. Extracts repo metadata, languages, contributors, commits, issues, README, and file tree via the GitHub API
2. Sends all that context to Claude AI
3. Generates a structured markdown report covering: purpose, architecture, code quality, strengths, weaknesses, and recommendations

---

## Setup in GitHub Codespaces

### Step 1 — Create the Codespace

1. Push this project to a GitHub repository
2. On GitHub, click **Code → Codespaces → Create codespace on main**
3. Wait for the container to build (it will auto-run `pip install -r requirements.txt`)

### Step 2 — Add your Anthropic API key

In the Codespace, go to **Settings → Codespace Secrets** and add:

| Secret name         | Value                         |
|---------------------|-------------------------------|
| `ANTHROPIC_API_KEY` | Your key from console.anthropic.com |
| `GITHUB_TOKEN`      | *(optional)* A GitHub PAT — increases API rate limit from 60 to 5000 req/hr |

Or create a `.env` file in the project root:

```bash
cp .env.example .env
# then edit .env and paste your key
```

### Step 3 — Run the server

```bash
python main.py
```

Codespaces will automatically forward port 8000 and offer to open it in your browser.

### Step 4 — Use it

Paste any public GitHub URL and click **Analyze**.

---

## Project structure

```
github-agent/
├── main.py                    # FastAPI app (routes + request handling)
├── agent.py                   # GitHub data fetcher + Claude analysis pipeline
├── requirements.txt           # Python dependencies
├── .env.example               # API key template
├── static/
│   └── index.html             # Frontend (single-file, no build step)
└── .devcontainer/
    └── devcontainer.json      # Codespaces environment config
```

## How each file works

| File | Role |
|------|------|
| `agent.py` | Parses GitHub URLs, fetches 7 types of repo data, builds the Claude prompt, calls the API, returns structured result |
| `main.py` | FastAPI server — one POST `/analyze` route, one GET `/` route that serves the HTML |
| `static/index.html` | Complete frontend: search box, example chips, repo summary card, markdown-rendered report |
| `.devcontainer/devcontainer.json` | Tells Codespaces to use Python 3.11, forward port 8000, and install requirements on startup |

## Example repos to try

- `https://github.com/fastapi/fastapi`
- `https://github.com/huggingface/transformers`
- `https://github.com/langchain-ai/langchain`
- `https://github.com/microsoft/vscode`
