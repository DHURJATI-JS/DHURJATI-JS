"""Rebuild the auto-updating parts of README.md from my portfolio site.

Reads https://my-website-three-mu-29.vercel.app/api/projects (the site already AI-analyses
every public repo) and /api/research, and rewrites these marked regions of README.md:

  <!-- FEATURED:START --> ... <!-- FEATURED:END --> the one project shown big under the header, picked
                                                      with one click (★ README) in the site's /admin.
                                                      readme/featured/<repo>.md is used if you wrote one
                                                      by hand (Deminic has one); otherwise the block is
                                                      made from the site's card + readme/overrides.json.
                                                      Left exactly as it is until something is picked.

  <!-- RESEARCH:START --> ... <!-- RESEARCH:END -->   research-grade projects: one big card each,
                                                      validators first. Empty (nothing shown at
                                                      all) while the site's research section is
                                                      OFF or has no cards.
  <!-- SPOTLIGHT:START --> ... <!-- SPOTLIGHT:END --> two big cards: the most recently updated
                                                      project and the most popular one (stars,
                                                      then forks). Rebuilt on every run, so it
                                                      follows your latest work every day.
  <!-- PROJECTS:START --> ... <!-- PROJECTS:END -->   project cards, each with the repo's social preview
                                                      picture, grouped like the site (your own
                                                      categories from the site's /admin, e.g. Games,
                                                      get their own group), "Other" always last
  <!-- STACK:START -->    ... <!-- STACK:END -->      tools used in projects that the
                                                      hand-written tech stack doesn't list yet, each
                                                      as a chip (logo + name) from readme/stack/; a
                                                      tool without a chip gets a plain name badge

Every project shows its stars and forks (linked to its stargazers / forks page on GitHub): live
counts from GitHub's public API, read with the workflow's built-in GITHUB_TOKEN (no personal token);
if GitHub can't be reached, the site's numbers are used. A hand-written featured block can show them
too: put <!-- STATS --> where the line should go.

Projects listed in readme/overrides.json keep their hand-written name, emoji, text and badges.
New public projects get a card from the site's AI summary, at the top of their group.
Hidden and private projects never appear (the site only publishes public, visible repos).
Uses only the Python standard library. Runs on GitHub Actions (.github/workflows/readme.yml) every
15 minutes, so every sync on the site (and every ★ README pick) reaches the README within ~15 minutes;
it only commits when the README actually changed. The site needs no token for any of this.

    python scripts/build_readme.py                  # update README.md in place
    python scripts/build_readme.py --source x.json  # use a saved /api/projects response (offline:
                                                    # its own star/fork counts, GitHub isn't asked)
    python scripts/build_readme.py --research-source r.json   # use a saved /api/research response
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
OVERRIDES = ROOT / "readme" / "overrides.json"
FEATURED_DIR = ROOT / "readme" / "featured"  # hand-written featured blocks: <repo name>.md
SITE = "https://my-website-three-mu-29.vercel.app"
API = f"{SITE}/api/projects"
RESEARCH_API = f"{SITE}/api/research"
OWNER = "DHURJATI-JS"
GITHUB_REPOS_API = f"https://api.github.com/users/{OWNER}/repos"  # public repos only

# canonical key -> (label, colour, simple-icons logo or "")
BADGES: dict[str, tuple[str, str, str]] = {
    "python": ("Python", "3776AB", "python"),
    "javascript": ("JavaScript", "F7DF1E", "javascript"),
    "html": ("HTML", "E34F26", "html5"),
    "css": ("CSS", "1572B6", "css3"),
    "bash": ("Bash", "4EAA25", "gnubash"),
    "powershell": ("PowerShell", "5391FE", "powershell"),
    "fastapi": ("FastAPI", "009688", "fastapi"),
    "flask": ("Flask", "000000", "flask"),
    "postgresql": ("PostgreSQL", "4169E1", "postgresql"),
    "postgresql+pgvector": ("PostgreSQL + pgvector", "336791", "postgresql"),
    "pgvector": ("pgvector", "336791", "postgresql"),
    "redis": ("Redis", "DC382D", "redis"),
    "docker": ("Docker", "2496ED", "docker"),
    "nginx": ("Nginx", "009639", "nginx"),
    "tailwind": ("Tailwind CSS", "06B6D4", "tailwindcss"),
    "bootstrap": ("Bootstrap", "7952B3", "bootstrap"),
    "jinja2": ("Jinja2", "B41717", "jinja"),
    "sqlalchemy": ("SQLAlchemy", "D71F00", "sqlalchemy"),
    "socketio": ("Socket.IO", "010101", "socketdotio"),
    "sse": ("Server-Sent Events", "1a1b27", ""),
    "gemma": ("Gemma", "4285F4", "google"),
    "gemma3": ("Gemma 3", "4285F4", "google"),
    "llamacpp": ("llama.cpp", "1a1b27", ""),
    "vllm": ("vLLM", "30A2FF", ""),
    "ollama": ("Ollama", "000000", "ollama"),
    "claude": ("Claude", "D97757", "claude"),
    "openai": ("OpenAI API", "412991", "openai"),
    "whisper": ("Whisper", "412991", "openai"),
    "opencv": ("OpenCV", "5C3EE8", "opencv"),
    "mediapipe": ("MediaPipe", "0097A7", ""),
    "tesseract": ("Tesseract", "3c3c3c", ""),
    "applevision": ("Apple Vision", "000000", "apple"),
    "kokoro": ("Kokoro TTS", "6A5ACD", ""),
    "locust": ("Locust", "2E7D32", ""),
    "cloudflare": ("Cloudflare", "F38020", "cloudflare"),
    "vercel": ("Vercel", "000000", "vercel"),
    "githubapi": ("GitHub API", "181717", "github"),
    "windows": ("Windows", "0078D6", "windows"),
    "linux": ("Linux", "FCC624", "linux"),
    "macos": ("macOS", "000000", "apple"),
}

# how the site's AI may spell a tool -> canonical key (keys are lower-cased, no spaces/dots/dashes)
ALIASES = {
    "py": "python", "js": "javascript", "html5": "html", "css3": "css", "shell": "bash",
    "postgres": "postgresql", "postgresqlpgvector": "postgresql+pgvector", "tailwindcss": "tailwind",
    "mdbootstrap": "bootstrap", "mdbootstrap9": "bootstrap", "jinja": "jinja2", "socketio": "socketio",
    "serversentevents": "sse", "gemma3": "gemma3", "gemma312b": "gemma3", "llamacpp": "llamacpp",
    "openaiapi": "openai", "whisperv3turbo": "whisper", "ocrtesseract": "tesseract", "tesserocr": "tesseract",
    "tesseractocr": "tesseract", "applevisionocr": "applevision", "kokorotts": "kokoro", "githubrestapi": "githubapi",
    "claudeapi": "claude", "anthropic": "claude", "chatgpt": "openai",
}

# Not worth a badge (too generic, or concepts rather than tools).
IGNORE = {"oop", "json", "http", "https", "firewall", "batch", "api", "rest", "restapi", "webcam", "ai", "llm"}

# Already shown in the hand-written tech stack (so they don't go into the auto "also used" row).
IN_STACK = {
    "python", "javascript", "html", "css", "bash", "powershell", "fastapi", "flask", "postgresql",
    "postgresql+pgvector", "pgvector", "redis", "nginx", "tailwind", "bootstrap", "sqlalchemy", "jinja2",
    "socketio", "sse", "gemma", "gemma3", "llamacpp", "vllm", "ollama", "claude", "openai", "whisper",
    "opencv", "mediapipe", "tesseract", "applevision", "kokoro", "linux", "macos", "windows", "docker",
    "cloudflare", "vercel", "githubapi", "locust",
}

# Tech-stack chips: the tool's logo and its proper name in one small picture, readme/stack/<file>.
# Logos from devicon (MIT), simple-icons (CC0-1.0) and Lobe Icons (MIT); see readme/stack/README.md.
# canonical key -> (file, name)
STACK_DIR = "readme/stack"
STACK_CHIPS: dict[str, tuple[str, str]] = {
    "python": ("python.svg", "Python"), "javascript": ("javascript.svg", "JavaScript"),
    "html": ("html.svg", "HTML"), "css": ("css.svg", "CSS"), "bash": ("bash.svg", "Bash"),
    "powershell": ("powershell.svg", "PowerShell"), "fastapi": ("fastapi.svg", "FastAPI"),
    "flask": ("flask.svg", "Flask"), "postgresql": ("postgresql.svg", "PostgreSQL"),
    "pgvector": ("pgvector.svg", "pgvector"), "redis": ("redis.svg", "Redis"),
    "sqlalchemy": ("sqlalchemy.svg", "SQLAlchemy"), "jinja2": ("jinja2.svg", "Jinja2"),
    "socketio": ("socketio.svg", "Socket.IO"), "sse": ("sse.svg", "Server-Sent Events"),
    "nginx": ("nginx.svg", "NGINX"), "tailwind": ("tailwindcss.svg", "Tailwind CSS"),
    "bootstrap": ("bootstrap.svg", "Bootstrap"), "gemma3": ("gemma3.svg", "Gemma 3"),
    "llamacpp": ("llamacpp.svg", "llama.cpp"), "vllm": ("vllm.svg", "vLLM"), "ollama": ("ollama.svg", "Ollama"),
    "openai": ("openai-api.svg", "OpenAI API"), "whisper": ("whisper.svg", "Whisper"),
    "opencv": ("opencv.svg", "OpenCV"), "mediapipe": ("mediapipe.svg", "MediaPipe"),
    "tesseract": ("tesseract.svg", "Tesseract OCR"), "applevision": ("apple-vision.svg", "Apple Vision"),
    "kokoro": ("kokoro.svg", "Kokoro TTS"), "linux": ("linux.svg", "Linux"), "macos": ("macos.svg", "macOS"),
    "windows": ("windows.svg", "Windows"), "docker": ("docker.svg", "Docker"),
    "cloudflare": ("cloudflare.svg", "Cloudflare"), "vercel": ("vercel.svg", "Vercel"),
    "locust": ("locust.svg", "Locust"), "amd": ("amd.svg", "AMD"), "clamav": ("clamav.svg", "ClamAV"),
    "flux": ("flux.svg", "FLUX"), "nvidia": ("nvidia.svg", "NVIDIA"), "piper": ("piper.svg", "Piper TTS"),
    "pipertts": ("piper.svg", "Piper TTS"), "qwen": ("qwen.svg", "Qwen"),
    "webaudio": ("web-audio.svg", "Web Audio API"), "webaudioapi": ("web-audio.svg", "Web Audio API"),
    "webaudioanalyser": ("web-audio.svg", "Web Audio API"), "webxr": ("webxr.svg", "WebXR"),
}

# What the site's AI says about a project rather than a tool it uses ("3D Game", "Browser-based"):
# still shown on the project cards, but not listed as tools in the tech stack.
NOT_TOOLS = {"3dgame", "browserbased"}

AI_TOOLS = {"gemma", "gemma3", "llamacpp", "vllm", "ollama", "claude", "openai", "whisper", "mediapipe",
            "tesseract", "opencv", "applevision", "kokoro"}
AI_WORDS = re.compile(r"\b(AI|LLMs?|machine learning|neural|GPT|Gemma|RAG)\b")

GROUPS = [("industry", "🚀 Industry & startup", 2, "✨"), ("social", "💚 Social impact", 3, "💡")]
# Projects moved to "Other" in the site's /admin (the AI never puts anything there). Always the LAST group.
OTHER_GROUP = ("other", "🧩 Other", 3, "🔹")
BUILTIN_KEYS = {"industry", "social", OTHER_GROUP[0]}
# Your own categories from the site's /admin (e.g. Games): shown after the built-in groups, before Other.
CUSTOM_EMOJI = {"games": "🎮", "robotics": "🤖", "research": "🔬", "tools": "🛠️", "learning": "📚"}

# Same validator types as the site's /admin research form.
VALIDATOR_KINDS = {
    "professor": "Professor / academic", "researcher": "Researcher", "industry": "Industry expert",
    "organisation": "Organisation / company", "institution": "University / institute",
    "government": "Government body", "peer_review": "Peer review", "user_study": "User study / field trial",
    "mentor": "Mentor / supervisor", "other": "Other",
}
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def canon(name: str) -> str:
    key = re.sub(r"[\s.\-_/()]", "", name.lower())
    return ALIASES.get(key, key)


def badge(key: str, style: str = "flat-square", fallback_label: str = "") -> str:
    label, colour, logo = BADGES.get(key, (fallback_label or key, "1a1b27", ""))
    text = label.replace("-", "--").replace("_", "__").replace(" ", "%20").replace("+", "%2B")
    logo_part = f"&logo={logo}&logoColor=white" if logo else ""
    return (f'<img src="https://img.shields.io/badge/{text}-{colour}?style={style}{logo_part}" '
            f'alt="{html.escape(label)}">')


def stack_chip(key: str, fallback_label: str = "") -> str:
    """A tech-stack chip (logo + name) from readme/stack/; a plain name badge if there is no chip for it yet."""
    chip = STACK_CHIPS.get(key)
    if not chip:
        return badge(key, "for-the-badge", fallback_label=fallback_label)
    file, label = chip
    return f'<img src="{STACK_DIR}/{file}" alt="{html.escape(label)}" height="32">'


def card_tech(project: dict) -> list[tuple[str, str]]:
    """Up to 4 (key, original name) badges for a card, most specific first."""
    out, seen = [], set()
    for name in project.get("tech") or []:
        key = canon(str(name))
        if key in IGNORE or key in seen or key in {"python", "html", "css", "javascript"}:
            continue
        seen.add(key)
        out.append((key, str(name)))
    return out[:4]


def first_sentences(text: str, limit: int = 230) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    sentences = re.split(r"(?<=[.!?])\s+", text)
    out = ""
    for s in sentences:
        if out and len(out) + 1 + len(s) > limit:
            break
        out = f"{out} {s}".strip()
    return out if out else text[:limit]


def is_ai(project: dict) -> bool:
    if any(canon(str(t)) in AI_TOOLS for t in project.get("tech") or []):
        return True
    blob = " ".join(str(project.get(k) or "") for k in ("title", "summary", "description"))
    return bool(AI_WORDS.search(blob))


def short_title(project: dict) -> str:
    title = (project.get("title") or project["name"]).strip()
    return title.split(":", 1)[0].strip() if ":" in title else title


def plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def star_fork(project: dict) -> tuple[int, int]:
    def num(key: str) -> int:
        try:
            return max(0, int(project.get(key) or 0))
        except (TypeError, ValueError):
            return 0
    return num("stars"), num("forks")


def stats_html(project: dict, url: str) -> str:
    """⭐ N stars · 🍴 N forks, linked to the repo's stargazers and forks pages (url: already escaped)."""
    stars, forks = star_fork(project)
    return (f'⭐ <a href="{url}/stargazers">{plural(stars, "star")}</a> · '
            f'🍴 <a href="{url}/forks">{plural(forks, "fork")}</a>')


def card_picture(project: dict, url: str, alt: str) -> str:
    """The repo's social preview (the site's card picture: GitHub social preview, else the README's
    first picture, else a generated card), linked to the repo. "" if the site has none."""
    banner = str(project.get("banner") or "")
    banner = safe_link(SITE + banner if banner.startswith("/") else banner)
    if not banner:
        return ""
    return f'<a href="{html.escape(url)}"><img src="{banner}" alt="{alt}" width="100%"></a>\n'


def render_card(project: dict, override: dict | None, width: int) -> str:
    url = project.get("html_url") or f"https://github.com/{OWNER}/{project['name']}"
    if override:
        emoji = override.get("emoji", "")
        name = html.escape(override.get("name") or short_title(project))
        blurb = override.get("blurb", "")  # trusted, may contain simple HTML
        badges = " ".join(badge(k) for k in override.get("tech", []))
    else:
        emoji = project["_emoji"]
        name = html.escape(short_title(project))
        blurb = html.escape(first_sentences(project.get("summary") or project.get("description") or ""))
        badges = " ".join(badge(k, fallback_label=orig) for k, orig in card_tech(project))
    return (f'<td width="{width}%" valign="top">\n'
            f'{card_picture(project, url, name)}'
            f'<h3><a href="{html.escape(url)}">{emoji} {name}</a></h3>\n'
            f'<sub>{stats_html(project, html.escape(url))}</sub><br><br>\n'
            f'{blurb}<br><br>\n{badges}\n</td>')


def render_group(members: list[dict], group: tuple, overrides: dict, known: list[str]) -> tuple[str, int]:
    key, heading, cols, default_emoji = group
    if not members:
        return "", 0
    new = sorted((p for p in members if p["name"].lower() not in known),
                 key=lambda p: p.get("created_at") or "", reverse=True)
    listed = sorted((p for p in members if p["name"].lower() in known),
                    key=lambda p: known.index(p["name"].lower()))
    width = 100 // cols
    cells = []
    for p in new + listed:
        p["_emoji"] = default_emoji
        cells.append(render_card(p, overrides.get(p["name"].lower()), width))
    rows = ["<tr>\n" + "\n".join(cells[i:i + cols]) + "\n</tr>" for i in range(0, len(cells), cols)]
    return f"### {heading}\n\n<table>\n" + "\n".join(rows) + "\n</table>", len(cells)


def render_projects(projects: list[dict], cfg: dict) -> tuple[str, int]:
    skip = {s.lower() for s in cfg.get("skip", [])}
    overrides = {k.lower(): v for k, v in cfg.get("projects", {}).items()}
    order = {g: [n.lower() for n in names] for g, names in cfg.get("order", {}).items()}

    ai, more, misc = [], [], []
    custom: dict[str, list[dict]] = {}
    for p in projects:
        if p["name"].lower() in skip or p.get("archived"):
            continue
        category = p.get("category") or "industry"
        if category == OTHER_GROUP[0]:
            misc.append(p)  # chosen by hand in the site's /admin: always the last group
        elif category not in BUILTIN_KEYS:
            custom.setdefault(category, []).append(p)  # your own category, also chosen by hand
        elif p["name"].lower() in overrides or is_ai(p):
            ai.append(p)
        else:
            more.append(p)

    parts, count = [], 0
    for group in GROUPS:
        members = [p for p in ai if (p.get("category") or "industry") == group[0]]
        block, n = render_group(members, group, overrides, order.get(group[0], []))
        if block:
            parts.append(block)
            count += n

    for key, members in custom.items():
        label = str(members[0].get("category_name") or key.replace("-", " ").title())
        group = (key, f"{CUSTOM_EMOJI.get(key, '📁')} {label}", 3, "🔹")
        block, n = render_group(members, group, overrides, order.get(key, []))
        if block:
            parts.append(block)
            count += n

    if more:
        lines = []
        for p in sorted(more, key=lambda p: p.get("created_at") or "", reverse=True):
            url = p.get("html_url") or f"https://github.com/{OWNER}/{p['name']}"
            text = first_sentences(p.get("summary") or p.get("description") or "", 140)
            lines.append(f"- [**{short_title(p)}**]({url}) <sub>{stats_html(p, html.escape(url))}</sub> · {text}"
                         .rstrip(" ·"))
        parts.append("### 🧰 More projects\n\n" + "\n".join(lines))
        count += len(more)

    block, n = render_group(misc, OTHER_GROUP, overrides, order.get(OTHER_GROUP[0], []))
    if block:
        parts.append(block)  # "Other" is always the last group
        count += n
    return "\n\n".join(parts), count


def nice_date(value: str) -> str:
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", value or "")
    if not m or not 1 <= int(m.group(2)) <= 12:
        return html.escape(value or "")
    return f"{int(m.group(3))} {MONTHS[int(m.group(2)) - 1]} {m.group(1)}"


def safe_link(url: str) -> str:
    url = (url or "").strip()
    return html.escape(url, quote=True) if re.match(r"^https?://", url, re.I) else ""


def render_research(items: list[dict], public_names: set[str], cfg: dict,
                    by_name: dict[str, dict] | None = None) -> str:
    """One big full-width card per research-grade project, validators first. "" = show nothing.
    by_name: the site's projects by lower-case name, for their stars and forks."""
    overrides = {k.lower(): v for k, v in cfg.get("projects", {}).items()}
    cards = []
    for item in items:
        name = str(item.get("name") or "")
        if not name or name.lower() not in public_names:
            continue  # only repos the site publishes (public + visible): never private ones
        validators = [v for v in item.get("validators") or [] if isinstance(v, dict) and v.get("name")]
        if not validators:
            continue
        override = overrides.get(name.lower()) or {}
        title = html.escape(override.get("name") or short_title(item))
        url = safe_link(item.get("html_url")) or f"https://github.com/{OWNER}/{html.escape(name)}"
        lines = [f'<td width="100%" valign="top">',
                 f'<h3><a href="{url}">🔬 {title}</a> '
                 f'<img src="https://img.shields.io/badge/Research--grade-validated-0f766e?style=flat-square" '
                 f'alt="Research-grade, validated"></h3>']
        project = (by_name or {}).get(name.lower())
        if project:
            lines.append(f"<sub>{stats_html(project, url)}</sub><br><br>")
        if item.get("topic"):
            lines.append(f'<b>Research topic:</b> {html.escape(item["topic"])}<br><br>')
        lines.append(f"✅ <b>Validated by ({len(validators)})</b>")
        lines.append("<ul>")
        for v in validators:
            bits = [f"<b>{html.escape(v['name'])}</b>", html.escape(VALIDATOR_KINDS.get(v.get("kind"), "Other"))]
            if v.get("organisation"):
                bits.append(html.escape(v["organisation"]))
            link = safe_link(v.get("link"))
            if link:
                bits.append(f'<a href="{link}">proof</a>')
            lines.append("<li>" + " · ".join(bits) + "</li>")
        lines.append("</ul>")
        if item.get("usage"):
            usage = "<br>".join(html.escape(line) for line in str(item["usage"]).splitlines() if line.strip())
            lines.append(f"🧪 <b>How it was used:</b> {usage}<br>")
        facts = []
        if item.get("where"):
            facts.append(f"📍 <b>Where:</b> {html.escape(item['where'])}")
        if item.get("when"):
            facts.append(f"🗓️ <b>When:</b> {nice_date(item['when'])}")
        if facts:
            lines.append(" &nbsp;·&nbsp; ".join(facts) + "<br>")
        lines.append("</td>")
        cards.append("<table>\n<tr>\n" + "\n".join(lines) + "\n</tr>\n</table>")
    if not cards:
        return ""
    return ("## 🔬 Research-grade projects\n\n"
            "<sub>Independently validated and used in real settings. Shown first.</sub>\n\n"
            + "\n\n".join(cards) + "\n\n---")


def render_stack_extras(projects: list[dict]) -> str:
    extra: dict[str, str] = {}
    for p in projects:
        for name in p.get("tech") or []:
            key = canon(str(name))
            if key and key not in IGNORE and key not in NOT_TOOLS and key not in IN_STACK and key not in extra:
                extra[key] = str(name)
    if not extra:
        return ""
    chips = " ".join(stack_chip(k, fallback_label=orig) for k, orig in sorted(extra.items()))
    return f"**Also used in my projects**\n\n{chips}"


def replace_region(text: str, name: str, body: str) -> str:
    pattern = re.compile(rf"(<!-- {name}:START -->)(.*?)(<!-- {name}:END -->)", re.S)
    if not pattern.search(text):
        raise SystemExit(f"README.md has no <!-- {name}:START --> / <!-- {name}:END --> markers")
    inner = f"\n{body}\n" if body else "\n"
    return pattern.sub(lambda m: m.group(1) + inner + m.group(3), text, count=1)


def fetch_json(url: str) -> object:
    """GET a JSON document from the site. The ?fresh= stamp skips the CDN cache, so a sync on the
    site shows up in the next run instead of up to 15 minutes later."""
    stamp = urllib.parse.urlencode({"fresh": int(time.time())})
    req = urllib.request.Request(f"{url}{'&' if '?' in url else '?'}{stamp}",
                                 headers={"User-Agent": "profile-readme-builder", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def fetch_counts() -> dict[str, tuple[int, int]]:
    """{repo name (lower case): (stars, forks)} for my public repos, live from GitHub's API (the site's
    copy is only as fresh as its last sync). On GitHub Actions this uses the workflow's built-in
    GITHUB_TOKEN (read-only use here; nothing to set up, no personal token); without it the anonymous
    limit (60 calls an hour) is plenty for one call per run. Raises on any problem."""
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
               "User-Agent": "profile-readme-builder"}
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    counts: dict[str, tuple[int, int]] = {}
    for page in range(1, 11):  # 100 a page
        query = urllib.parse.urlencode({"type": "owner", "per_page": 100, "page": page})
        req = urllib.request.Request(f"{GITHUB_REPOS_API}?{query}", headers=headers)
        with urllib.request.urlopen(req, timeout=30) as resp:
            batch = json.load(resp)
        if not isinstance(batch, list):
            raise ValueError("unexpected GitHub response")
        for repo in batch:
            if isinstance(repo, dict) and repo.get("name") and not repo.get("private"):
                counts[str(repo["name"]).lower()] = (max(0, int(repo.get("stargazers_count") or 0)),
                                                     max(0, int(repo.get("forks_count") or 0)))
        if len(batch) < 100:
            break
    return counts


def apply_counts(projects: list[dict], counts: dict[str, tuple[int, int]]) -> int:
    """Use GitHub's live star/fork counts where it has them (the site's numbers stay for the rest)."""
    updated = 0
    for p in projects:
        live = counts.get(str(p["name"]).lower())
        if live:
            p["stars"], p["forks"] = live
            updated += 1
    return updated


def load_research(source: str | None) -> list[dict]:
    """The site's research-grade projects ([] while its research section is OFF)."""
    if source:
        data = json.loads(Path(source).read_text(encoding="utf-8"))
    else:
        data = fetch_json(RESEARCH_API)
    items = data.get("projects") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise ValueError("unexpected /api/research response")
    return [i for i in items if isinstance(i, dict)] if data.get("enabled") else []


# ----------------------------------------------------------------- spotlight --
def _spot_card(project: dict, override: dict | None, label: str, lead: str = "") -> str:
    url = safe_link(project.get("html_url")) or f"https://github.com/{OWNER}/{html.escape(project['name'])}"
    if override:
        emoji = override.get("emoji", "")
        name = html.escape(override.get("name") or short_title(project))
        blurb = override.get("blurb", "")  # trusted, may contain simple HTML
    else:
        emoji = ""
        name = html.escape(short_title(project))
        blurb = html.escape(first_sentences(project.get("summary") or project.get("description") or "", 200))
    banner = str(project.get("banner") or "")
    banner = safe_link(SITE + banner if banner.startswith("/") else banner)  # the site's generated cards are relative
    lines = [f'<td width="50%" valign="top">', f"<h3>{label}</h3>"]
    if banner:
        lines.append(f'<a href="{url}"><img src="{banner}" alt="{name}" width="100%"></a>')
    lines += [f'<h4><a href="{url}">{(emoji + " ") if emoji else ""}{name}</a></h4>', f"{blurb}<br><br>",
              f"<sub>{lead + ' · ' if lead else ''}{stats_html(project, url)}</sub>", "</td>"]
    return "\n".join(lines)


def render_spotlight(projects: list[dict], cfg: dict) -> str:
    """Latest work (most recently pushed) + most popular (stars, then forks). "" if nothing to show."""
    overrides = {k.lower(): v for k, v in cfg.get("projects", {}).items()}
    pool = [p for p in projects if not p.get("archived") and p["name"].lower() != OWNER.lower()]
    if not pool:
        return ""
    latest = max(pool, key=lambda p: p.get("updated_at") or "")
    ranked = sorted(pool, key=lambda p: (int(p.get("stars") or 0), int(p.get("forks") or 0),
                                         p.get("updated_at") or ""), reverse=True)
    popular = next((p for p in ranked if p is not latest), None)

    cells = [_spot_card(latest, overrides.get(latest["name"].lower()), "🆕 Latest work",
                        f"🕒 Updated {nice_date((latest.get('updated_at') or '')[:10])}")]
    if popular:
        cells.append(_spot_card(popular, overrides.get(popular["name"].lower()), "🔥 Most popular"))
    return ("## 🔦 Spotlight\n\n<sub>Refreshed every day from my portfolio site.</sub>\n\n<table>\n<tr>\n"
            + "\n".join(cells) + "\n</tr>\n</table>\n\n---")


# ------------------------------------------------------------------ featured --
KEEP = object()  # "leave the featured block exactly as it is"


def render_featured(projects: list[dict], choice: object, cfg: dict) -> object:
    """The big block under the header, picked with ★ README in the site's /admin.

    Returns KEEP (leave the block as it is: nothing picked on the site yet, an older site, or the
    pick isn't published right now), "" (no featured block) or the block's markdown."""
    if not isinstance(choice, str):
        return KEEP  # null = never picked in /admin (or an older site without the field)
    name = choice.strip()
    if not name:
        return ""
    project = next((p for p in projects if p["name"].lower() == name.lower()), None)
    if project is None:
        return KEEP  # the site only publishes visible repos; don't drop the block on a hiccup
    if FEATURED_DIR.is_dir():  # a hand-written block wins (matched by file name, never built from input)
        for path in sorted(FEATURED_DIR.glob("*.md")):
            if path.stem.lower() == name.lower():
                url = safe_link(project.get("html_url")) or f"https://github.com/{OWNER}/{html.escape(project['name'])}"
                return (path.read_text(encoding="utf-8").strip()
                        .replace("<!-- STATS -->", f"<sub>{stats_html(project, url)}</sub>"))

    override = {k.lower(): v for k, v in cfg.get("projects", {}).items()}.get(name.lower()) or {}
    url = safe_link(project.get("html_url")) or f"https://github.com/{OWNER}/{html.escape(project['name'])}"
    title = html.escape(override.get("name") or short_title(project))
    blurb = override.get("blurb") or html.escape(  # an override's blurb is trusted (may hold simple HTML)
        first_sentences(project.get("summary") or project.get("description") or "", 320))
    points = [html.escape(str(x).strip()) for x in project.get("key_points") or [] if str(x).strip()][:5]
    banner = str(project.get("banner") or "")
    banner = safe_link(SITE + banner if banner.startswith("/") else banner)
    if override.get("tech"):
        badges = [badge(k) for k in override["tech"]]
    else:
        badges = [badge(k, fallback_label=orig) for k, orig in card_tech(project)]
    repo_label = urllib.parse.quote(project["name"].replace("-", "--").replace("_", "__"), safe="")
    buttons = [f'<a href="{url}"><img src="https://img.shields.io/badge/View%20the%20code-{repo_label}-7aa2f7'
               f'?style=for-the-badge&logo=github" alt="View the code"></a>']
    homepage = safe_link(project.get("homepage"))
    if homepage:
        buttons.append(f'<a href="{homepage}"><img src="https://img.shields.io/badge/Live%20demo-open-bb9af7'
                       f'?style=for-the-badge&logo=googlechrome&logoColor=white" alt="Live demo"></a>')
    facts = [stats_html(project, url)]
    if project.get("license"):
        facts.append(html.escape(str(project["license"])))

    lines = [f"## 🌟 Featured: {title}", ""]
    if banner:
        lines += [f'<a href="{url}"><img src="{banner}" alt="{title}" width="100%"></a>', ""]
    lines += ["<table>", "<tr>", '<td width="60%" valign="top">', "", f"<p><b>{blurb}</b></p>"]
    if points:
        lines += ["<ul>", *(f"<li>{p}</li>" for p in points), "</ul>"]
    lines += ["", "\n".join(buttons), "", "</td>", '<td width="40%" valign="top" align="center">', "",
              "<b>Built with</b><br><br>", "", " ".join(badges) or "—", "", "<br><br>",
              f"<sub>{' · '.join(facts)}</sub>", "", "</td>", "</tr>", "</table>", "", "---"]
    return "\n".join(lines)


def load_projects(source: str | None) -> tuple[list[dict], object]:
    """(visible projects, the ★ README pick: a repo name, "" for none, None if never picked)."""
    if source:
        data = json.loads(Path(source).read_text(encoding="utf-8"))
    else:
        data = fetch_json(API)
    projects = data.get("projects") if isinstance(data, dict) else None
    if not isinstance(projects, list):
        raise ValueError("unexpected /api/projects response")
    return [p for p in projects if isinstance(p, dict) and p.get("name")], data.get("readme_featured")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", help="read projects from this JSON file instead of the live site")
    parser.add_argument("--research-source", help="read research projects from this JSON file instead of the live site")
    args = parser.parse_args()

    try:
        projects, featured = load_projects(args.source)
    except Exception as exc:  # noqa: BLE001 - site down: keep the README as it is
        print(f"Could not load projects ({exc}); README left unchanged.")
        return 0

    if not args.source:  # a saved response (--source) keeps its own counts: no network
        try:
            counts = fetch_counts()
        except Exception as exc:  # noqa: BLE001 - GitHub hiccup: the site's star/fork numbers are used
            print(f"Could not load live star/fork counts from GitHub ({exc}); using the site's numbers.")
        else:
            print(f"Live star/fork counts from GitHub for {apply_counts(projects, counts)} projects.")

    cfg = json.loads(OVERRIDES.read_text(encoding="utf-8"))
    text = README.read_text(encoding="utf-8")
    previous = len(re.findall(r'<td width="\d+%" valign="top">', text.split("<!-- PROJECTS:START -->")[-1]
                              .split("<!-- PROJECTS:END -->")[0]))
    body, count = render_projects(projects, cfg)
    if previous and count < previous // 2:
        print(f"Only {count} projects (README has {previous}); the site may be mid-sync. Left unchanged.")
        return 0

    new_text = replace_region(text, "PROJECTS", body)
    block = render_featured(projects, featured, cfg)
    if block is not KEEP:
        if "<!-- FEATURED:START -->" in new_text:
            new_text = replace_region(new_text, "FEATURED", block)
        else:
            print("README.md has no <!-- FEATURED:START --> / <!-- FEATURED:END --> markers; featured block skipped.")
    new_text = replace_region(new_text, "SPOTLIGHT", render_spotlight(projects, cfg))
    new_text = replace_region(new_text, "STACK", render_stack_extras(projects))
    try:
        research = load_research(args.research_source)
    except Exception as exc:  # noqa: BLE001 - site down or older deploy: keep that part as it is
        print(f"Could not load research projects ({exc}); research section left unchanged.")
    else:
        public_names = {p["name"].lower() for p in projects}
        by_name = {p["name"].lower(): p for p in projects}
        new_text = replace_region(new_text, "RESEARCH", render_research(research, public_names, cfg, by_name))
    if new_text == text:
        print("README already up to date.")
    else:
        README.write_text(new_text, encoding="utf-8")
        print(f"README updated: {count} project entries.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
