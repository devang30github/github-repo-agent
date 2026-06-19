"""
agent.py — GitHub data fetcher + Groq analysis engine

Responsibilities:
1. Parse any GitHub URL into owner/repo
2. Fetch repo metadata, file tree, README, languages, contributors, recent commits, open issues
3. Build a rich context prompt and send to Groq (via OpenAI-compatible SDK) for analysis
4. Return a structured report as a Python dict
"""

import os
import re
import base64
import httpx
from openai import OpenAI

# ── GitHub helpers ────────────────────────────────────────────────────────────

def parse_github_url(url: str) -> tuple[str, str]:
    """
    Extract owner and repo name from any GitHub URL format.
    Handles:
      https://github.com/owner/repo
      https://github.com/owner/repo.git
      https://github.com/owner/repo/tree/main/...
    """
    pattern = r"github\.com[/:]([^/]+)/([^/\s\.]+)"
    match = re.search(pattern, url)
    if not match:
        raise ValueError(f"Could not parse GitHub URL: {url}")
    owner = match.group(1)
    repo = match.group(2).removesuffix(".git")
    return owner, repo


def build_headers() -> dict:
    """Build GitHub API headers. Adds auth token if available (raises rate limit)."""
    headers = {"Accept": "application/vnd.github+json"}
    token = os.getenv("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


async def gh_get(client: httpx.AsyncClient, path: str) -> dict | list | None:
    """Make a single GitHub API GET request. Returns None on 404."""
    url = f"https://api.github.com{path}"
    resp = await client.get(url)
    if resp.status_code == 404:
        return None
    resp.raise_for_status()
    return resp.json()


# ── Data fetching ─────────────────────────────────────────────────────────────

async def fetch_repo_data(owner: str, repo: str) -> dict:
    """
    Fetch all useful data for a repository in parallel-ish calls.
    Returns a dict with keys: meta, languages, contributors, commits,
                               issues, readme, tree
    """
    headers = build_headers()

    async with httpx.AsyncClient(headers=headers, timeout=20) as client:

        # 1. Core repo metadata (stars, forks, description, license, topics, etc.)
        meta = await gh_get(client, f"/repos/{owner}/{repo}")
        if meta is None:
            raise ValueError(f"Repository '{owner}/{repo}' not found or is private.")

        # 2. Language breakdown (bytes per language)
        languages = await gh_get(client, f"/repos/{owner}/{repo}/languages") or {}

        # 3. Top contributors (up to 10)
        contributors_raw = await gh_get(client, f"/repos/{owner}/{repo}/contributors?per_page=10") or []
        contributors = [
            {"login": c["login"], "contributions": c["contributions"]}
            for c in contributors_raw[:10]
        ]

        # 4. Recent commits (last 10 on default branch)
        commits_raw = await gh_get(client, f"/repos/{owner}/{repo}/commits?per_page=10") or []
        commits = [
            {
                "sha": c["sha"][:7],
                "message": c["commit"]["message"].split("\n")[0],  # first line only
                "author": c["commit"]["author"]["name"],
                "date": c["commit"]["author"]["date"][:10],
            }
            for c in commits_raw[:10]
        ]

        # 5. Open issues (up to 10, excluding pull requests)
        issues_raw = await gh_get(client, f"/repos/{owner}/{repo}/issues?state=open&per_page=10") or []
        issues = [
            {
                "number": i["number"],
                "title": i["title"],
                "labels": [l["name"] for l in i.get("labels", [])],
            }
            for i in issues_raw
            if "pull_request" not in i  # exclude PRs (they appear in issues endpoint)
        ][:10]

        # 6. README content (decoded from base64)
        readme_raw = await gh_get(client, f"/repos/{owner}/{repo}/readme")
        readme_text = ""
        if readme_raw and readme_raw.get("content"):
            try:
                readme_text = base64.b64decode(readme_raw["content"]).decode("utf-8", errors="ignore")
                # Truncate long READMEs to keep prompt manageable
                readme_text = readme_text[:4000]
            except Exception:
                readme_text = "[Could not decode README]"

        # 7. File tree (top-level only, to understand project structure)
        tree_raw = await gh_get(client, f"/repos/{owner}/{repo}/git/trees/HEAD?recursive=false")
        tree = []
        if tree_raw and "tree" in tree_raw:
            tree = [
                item["path"]
                for item in tree_raw["tree"]
                if item["type"] in ("blob", "tree")
            ][:60]  # cap at 60 entries

    return {
        "meta": meta,
        "languages": languages,
        "contributors": contributors,
        "commits": commits,
        "issues": issues,
        "readme": readme_text,
        "tree": tree,
    }


# ── Prompt builder ────────────────────────────────────────────────────────────

def build_analysis_prompt(owner: str, repo: str, data: dict) -> str:
    """
    Build the full context string that we send to Groq for analysis.
    We structure it as clearly labeled sections so the LLM has everything it needs.
    """
    meta = data["meta"]

    # Summarise language percentages
    total_bytes = sum(data["languages"].values()) or 1
    lang_summary = ", ".join(
        f"{lang} ({round(bytes_/total_bytes*100, 1)}%)"
        for lang, bytes_ in sorted(data["languages"].items(), key=lambda x: -x[1])
    ) or "Unknown"

    contributors_str = "\n".join(
        f"  - {c['login']}: {c['contributions']} commits"
        for c in data["contributors"]
    ) or "  None found"

    commits_str = "\n".join(
        f"  [{c['date']}] {c['sha']} — {c['author']}: {c['message']}"
        for c in data["commits"]
    ) or "  None found"

    issues_str = "\n".join(
        f"  #{i['number']}: {i['title']} [{', '.join(i['labels']) or 'no labels'}]"
        for i in data["issues"]
    ) or "  No open issues"

    tree_str = "\n".join(f"  {p}" for p in data["tree"]) or "  Could not fetch"

    prompt = f"""You are a senior software engineer performing a professional code repository analysis.
Analyze the following GitHub repository and produce a detailed, structured report.

═══════════════════════════════════════════════
REPOSITORY: {owner}/{repo}
═══════════════════════════════════════════════

── METADATA ──────────────────────────────────
Name        : {meta.get('full_name')}
Description : {meta.get('description') or 'No description provided'}
Homepage    : {meta.get('homepage') or 'N/A'}
Stars       : {meta.get('stargazers_count', 0):,}
Forks       : {meta.get('forks_count', 0):,}
Watchers    : {meta.get('watchers_count', 0):,}
Open Issues : {meta.get('open_issues_count', 0):,}
License     : {meta.get('license', {}).get('name', 'None') if meta.get('license') else 'None'}
Created     : {meta.get('created_at', '')[:10]}
Last Push   : {meta.get('pushed_at', '')[:10]}
Default Branch: {meta.get('default_branch', 'main')}
Topics      : {', '.join(meta.get('topics', [])) or 'None'}

── LANGUAGES ─────────────────────────────────
{lang_summary}

── FILE STRUCTURE (top-level) ────────────────
{tree_str}

── TOP CONTRIBUTORS ──────────────────────────
{contributors_str}

── RECENT COMMITS (last 10) ──────────────────
{commits_str}

── OPEN ISSUES (up to 10) ────────────────────
{issues_str}

── README (first 4000 chars) ─────────────────
{data['readme'] or 'No README found'}

═══════════════════════════════════════════════
END OF REPOSITORY DATA
═══════════════════════════════════════════════

Now produce a professional analysis report with EXACTLY the following sections.
Use markdown formatting. Be specific, technical, and insightful. Avoid generic filler.

## 📋 Executive Summary
2-3 sentences on what this project is, who it's for, and its current maturity.

## 🎯 Project Purpose & Use Case
What problem does it solve? Who are the target users?

## 🏗️ Architecture & Technical Stack
What technologies, frameworks, and patterns are used? Infer from languages, file names, and README.

## 📁 Project Structure Analysis
Comment on the organisation, naming conventions, and what the file layout reveals about the project's design.

## 💡 Code Quality Signals
Based on available signals (commit frequency, issue count, contributor count, README quality, test files present?), rate and comment on:
- Documentation quality
- Community activity
- Maintenance health
- Test coverage (inferred)

## 🌟 Strengths
3-5 specific strengths of this project.

## ⚠️ Areas for Improvement
3-5 specific, actionable suggestions.

## 🔮 Recommendations
If someone wanted to contribute to or use this project, what should they know or do first?

## 📊 Quick Stats Summary
Present key numbers in a clean table (stars, forks, contributors, commits shown, open issues, primary language, license, age).
"""
    return prompt


# ── Main entry point ──────────────────────────────────────────────────────────

async def analyze_repository(url: str) -> dict:
    """
    Full pipeline:
      URL → parse → fetch GitHub data → build prompt → Groq analysis → return report dict
    """
    # Step 1: Parse URL
    owner, repo = parse_github_url(url)

    # Step 2: Fetch all GitHub data
    data = await fetch_repo_data(owner, repo)

    # Step 3: Build the analysis prompt
    prompt = build_analysis_prompt(owner, repo, data)

    # Step 4: Send to Groq via OpenAI-compatible SDK
    client = OpenAI(
        api_key=os.getenv("GROQ_API_KEY"),
        base_url="https://api.groq.com/openai/v1",
    )
    message = client.chat.completions.create(
        model="llama-3.3-70b-versatile",   # best free-tier model on Groq
        max_tokens=2048,
        messages=[{"role": "user", "content": prompt}],
    )
    report_markdown = message.choices[0].message.content

    # Step 5: Package response
    meta = data["meta"]
    return {
        "owner": owner,
        "repo": repo,
        "full_name": meta.get("full_name"),
        "description": meta.get("description") or "",
        "stars": meta.get("stargazers_count", 0),
        "forks": meta.get("forks_count", 0),
        "language": meta.get("language") or "Unknown",
        "avatar_url": meta.get("owner", {}).get("avatar_url", ""),
        "html_url": meta.get("html_url", url),
        "report": report_markdown,
    }
