import base64
import html
import json
import os
import re
import urllib.request
from datetime import datetime, timezone

USERNAME = os.environ.get("GH_USERNAME") or os.environ.get("GITHUB_REPOSITORY_OWNER") or "LostDiscipleAkaza"
TOKEN = os.environ.get("TOKEN", "")

LANG_COLORS = {
    "Python": "#3572A5",
    "C": "#555555",
    "C++": "#f34b7d",
    "Java": "#b07219",
    "JavaScript": "#f1e05a",
    "TypeScript": "#3178c6",
    "HTML": "#e34c26",
    "CSS": "#7c3aed",
    "Shell": "#89e051",
    "Bash": "#89e051",
    "Go": "#00ADD8",
    "Rust": "#dea584",
}

HOLO_GRAD_DEF = """    <linearGradient id="holoGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#38bdf8" />
      <stop offset="22%" stop-color="#818cf8" />
      <stop offset="45%" stop-color="#c084fc" />
      <stop offset="68%" stop-color="#f472b6" />
      <stop offset="85%" stop-color="#fbbf24" />
      <stop offset="100%" stop-color="#34d399" />
    </linearGradient>
    <linearGradient id="holoSoft" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#38bdf8" stop-opacity="0.14" />
      <stop offset="50%" stop-color="#c084fc" stop-opacity="0.08" />
      <stop offset="100%" stop-color="#34d399" stop-opacity="0.14" />
    </linearGradient>
    <linearGradient id="cardBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0a0c14" />
      <stop offset="100%" stop-color="#111320" />
    </linearGradient>"""

FONT_SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
FONT_MONO = "ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace"


def http_get_bytes(url, headers=None):
    req_headers = {"User-Agent": "GitHub-Profile-Sync"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.read()


def fetch_graphql_stats(username, token):
    if not token:
        return None
    url = "https://api.github.com/graphql"
    query = """
    query($login: String!) {
      user(login: $login) {
        name
        login
        bio
        createdAt
        contributionsCollection {
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionCount
                contributionLevel
              }
            }
          }
        }
        repositories(privacy: PUBLIC, first: 100, ownerAffiliations: OWNER, isFork: false, orderBy: {field: UPDATED_AT, direction: DESC}) {
          totalCount
          nodes {
            name
            description
            stargazerCount
            forkCount
            primaryLanguage {
              name
              color
            }
            languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
              edges {
                size
                node {
                  name
                  color
                }
              }
            }
          }
        }
        followers {
          totalCount
        }
      }
    }
    """
    req = urllib.request.Request(
        url,
        data=json.dumps({"query": query, "variables": {"login": username}}).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "GitHub-Profile-Sync",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            return payload.get("data", {}).get("user")
    except Exception as e:
        print(f"GraphQL request error: {e}")
        return None


def level_str_to_int(level_str):
    mapping = {
        "NONE": 0,
        "FIRST_QUARTILE": 1,
        "SECOND_QUARTILE": 2,
        "THIRD_QUARTILE": 3,
        "FOURTH_QUARTILE": 4,
    }
    return mapping.get(level_str, 0)


def fetch_public_fallback(username):
    auth_hdr = {"Authorization": f"Bearer {TOKEN}"} if TOKEN else {}
    user = json.loads(http_get_bytes(f"https://api.github.com/users/{username}", auth_hdr).decode("utf-8"))
    repos = json.loads(
        http_get_bytes(f"https://api.github.com/users/{username}/repos?per_page=100&sort=updated", auth_hdr).decode("utf-8")
    )

    own_repos = [r for r in repos if not r.get("fork")]
    lang_totals = {}
    for r in own_repos:
        try:
            langs = json.loads(http_get_bytes(r["languages_url"], auth_hdr).decode("utf-8"))
            for k, v in langs.items():
                lang_totals[k] = lang_totals.get(k, 0) + v
        except Exception:
            pass

    cal_html = http_get_bytes(f"https://github.com/users/{username}/contributions").decode("utf-8", errors="ignore")
    day_matches = re.findall(r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*data-level="(\d)"', cal_html)
    day_map = {d: int(lvl) for d, lvl in day_matches}
    sorted_days = sorted(day_map.items())

    total_match = re.search(r'(\d[\d,]*)\s+contributions\s+in\s+the\s+last\s+year', cal_html)
    total_contribs = int(total_match.group(1).replace(",", "")) if total_match else None

    return {
        "name": user.get("name") or username,
        "login": user.get("login") or username,
        "created_year": (user.get("created_at") or "2025")[:4],
        "public_repos": user.get("public_repos") or len(repos),
        "followers": user.get("followers") or 0,
        "total_stars": sum(r.get("stargazers_count", 0) for r in repos),
        "contribs": total_contribs,
        "days": sorted_days,
        "own_repos": [
            {
                "name": r["name"],
                "description": r.get("description") or "",
                "stars": r.get("stargazers_count", 0),
                "forks": r.get("forks_count", 0),
                "language": r.get("language") or "Code",
            }
            for r in own_repos
        ],
        "lang_totals": lang_totals,
    }


def collect_profile_data():
    gql = fetch_graphql_stats(USERNAME, TOKEN) if TOKEN else None

    if gql:
        cal = gql.get("contributionsCollection", {}).get("contributionCalendar", {})
        days = []
        for w in cal.get("weeks", []):
            for d in w.get("contributionDays", []):
                days.append((d["date"], level_str_to_int(d["contributionLevel"])))
        days.sort(key=lambda x: x[0])

        repo_nodes = gql.get("repositories", {}).get("nodes", [])
        lang_totals = {}
        own_repos = []
        for node in repo_nodes:
            pl = node.get("primaryLanguage") or {}
            own_repos.append(
                {
                    "name": node["name"],
                    "description": node.get("description") or "",
                    "stars": node.get("stargazerCount", 0),
                    "forks": node.get("forkCount", 0),
                    "language": pl.get("name") or "Code",
                }
            )
            for edge in node.get("languages", {}).get("edges", []):
                lname = edge["node"]["name"]
                lang_totals[lname] = lang_totals.get(lname, 0) + edge["size"]

        try:
            rest_user = json.loads(
                http_get_bytes(f"https://api.github.com/users/{USERNAME}", {"Authorization": f"Bearer {TOKEN}"}).decode("utf-8")
            )
            public_repos_count = rest_user.get("public_repos", gql.get("repositories", {}).get("totalCount", 0))
        except Exception:
            public_repos_count = gql.get("repositories", {}).get("totalCount", 0)

        return {
            "name": gql.get("name") or USERNAME,
            "login": gql.get("login") or USERNAME,
            "created_year": (gql.get("createdAt") or "2025")[:4],
            "public_repos": public_repos_count,
            "followers": gql.get("followers", {}).get("totalCount", 0),
            "total_stars": sum(r["stars"] for r in own_repos),
            "contribs": cal.get("totalContributions"),
            "days": days,
            "own_repos": own_repos,
            "lang_totals": lang_totals,
        }

    return fetch_public_fallback(USERNAME)


def compute_streaks(days):
    best_streak = 0
    run = 0
    for _, lvl in days:
        if lvl > 0:
            run += 1
            if run > best_streak:
                best_streak = run
        else:
            run = 0

    current_streak = 0
    idx = len(days) - 1
    if idx >= 0 and days[idx][1] == 0:
        idx -= 1
    while idx >= 0 and days[idx][1] > 0:
        current_streak += 1
        idx -= 1
    return current_streak, best_streak


def wrap_text(text, max_chars=46, max_lines=2):
    text = (text or "").strip()
    if not text:
        return ["Open-source repository & tools."]
    words = text.split()
    lines = []
    cur = ""
    for w in words:
        candidate = f"{cur} {w}".strip()
        if len(candidate) <= max_chars:
            cur = candidate
        else:
            lines.append(cur)
            cur = w
            if len(lines) == max_lines:
                break
    if len(lines) < max_lines and cur:
        lines.append(cur)
    elif len(lines) == max_lines and cur:
        last = lines[-1]
        if len(last) > max_chars - 3:
            last = last[: max_chars - 3].rstrip()
        lines[-1] = last + "..."
    return lines


def load_avatar_data_uri():
    avatar_path = os.path.join("skins", "avatar.jpg")
    if os.path.exists(avatar_path):
        with open(avatar_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("ascii")
        return f"data:image/jpeg;base64,{b64}"
    return ""


def get_top_languages(lang_totals, limit=5):
    total = sum(lang_totals.values()) or 1
    items = sorted(lang_totals.items(), key=lambda x: -x[1])[:limit]
    result = []
    for name, val in items:
        pct = max(1, round(val * 100 / total))
        color = LANG_COLORS.get(name, "#818cf8")
        result.append((name, pct, color))
    return result


def build_holo_hero_svg(data, current_streak, best_streak, top_langs):
    avatar_uri = load_avatar_data_uri()
    name = html.escape(data["name"])
    login = html.escape(data["login"])
    year = datetime.now(timezone.utc).year
    since_year = html.escape(data["created_year"])
    stars = data["total_stars"]
    followers = data["followers"]
    contribs = data["contribs"] or 0
    repos_count = data["public_repos"]

    top3 = top_langs[:3]
    pwr_rows = []
    for idx, (lname, pct, lcol) in enumerate(top3):
        y = 248 + idx * 24
        pwr_rows.append(
            f'      <rect x="20" y="{y - 10}" width="12" height="12" rx="3" fill="{lcol}" />\n'
            f'      <text x="40" y="{y}" fill="#e2e8f0" font-size="12" font-weight="600" font-family="{FONT_SANS}">{html.escape(lname)}</text>\n'
            f'      <text x="285" y="{y}" fill="#94a3b8" font-size="11.5" font-weight="600" text-anchor="end" font-family="{FONT_MONO}">{pct} PWR</text>'
        )
    pwr_svg = "\n".join(pwr_rows)

    avatar_tag = (
        f'<image href="{avatar_uri}" x="20" y="46" width="265" height="156" preserveAspectRatio="xMidYMid slice" clip-path="url(#avatarClip)" />'
        if avatar_uri
        else '<rect x="20" y="46" width="265" height="156" rx="10" fill="#1e293b" />'
    )

    return f"""<svg width="100%" viewBox="0 0 854 390" xmlns="http://www.w3.org/2000/svg">
  <defs>
{HOLO_GRAD_DEF}
    <clipPath id="avatarClip">
      <rect x="20" y="46" width="265" height="156" rx="10" />
    </clipPath>
    <radialGradient id="ambientGlow" cx="22%" cy="50%" r="55%">
      <stop offset="0%" stop-color="#818cf8" stop-opacity="0.18" />
      <stop offset="60%" stop-color="#38bdf8" stop-opacity="0.06" />
      <stop offset="100%" stop-color="#0a0c14" stop-opacity="0" />
    </radialGradient>
  </defs>

  <!-- Outer Dark Frame -->
  <rect x="1" y="1" width="852" height="388" rx="18" fill="url(#cardBg)" stroke="#1e2235" stroke-width="1.5" />
  <rect x="1" y="1" width="852" height="388" rx="18" fill="url(#ambientGlow)" />

  <!-- Tilted Holographic Collectible Card -->
  <g transform="translate(46, 36) rotate(-3)">
    <rect x="0" y="0" width="305" height="324" rx="16" fill="#0f121d" stroke="url(#holoGrad)" stroke-width="3.2" />
    <rect x="2" y="2" width="301" height="320" rx="14" fill="url(#holoSoft)" />

    <!-- Card Header -->
    <text x="20" y="30" fill="#f8fafc" font-size="16" font-weight="700" font-family="{FONT_SANS}">{name}</text>
    <text x="285" y="30" fill="#fbbf24" font-size="13" font-weight="700" text-anchor="end" font-family="{FONT_MONO}">★ {stars}</text>

    <!-- Portrait -->
    {avatar_tag}
    <rect x="20" y="46" width="265" height="156" rx="10" fill="none" stroke="#ffffff" stroke-opacity="0.12" stroke-width="1" />

    <!-- Metadata Line -->
    <text x="20" y="222" fill="#94a3b8" font-size="9.5" font-weight="600" letter-spacing="1.2" font-family="{FONT_MONO}">COLLECTOR · {repos_count} REPOS · SINCE {since_year}</text>
    <line x1="20" y1="230" x2="285" y2="230" stroke="#1e2438" stroke-width="1" />

    <!-- Top Language Powers -->
{pwr_svg}
  </g>

  <!-- Right Side Details & Stat Grid -->
  <g transform="translate(392, 46)">
    <text x="0" y="14" fill="#94a3b8" font-size="11" font-weight="600" letter-spacing="2" font-family="{FONT_MONO}">COLLECTOR&apos;S EDITION · {year}</text>
    <text x="0" y="54" fill="#ffffff" font-size="32" font-weight="800" font-family="{FONT_SANS}">@{login}</text>
    <text x="0" y="80" fill="#94a3b8" font-size="13.5" font-weight="500" font-family="{FONT_SANS}">Cybersecurity • C • Python • Java (OOP) • Bash</text>

    <!-- 2x2 Stat Tiles -->
    <g transform="translate(0, 108)">
      <!-- Tile 1: Stars -->
      <rect x="0" y="0" width="202" height="84" rx="12" fill="#131624" stroke="#22273d" stroke-width="1.2" />
      <text x="20" y="38" fill="#c084fc" font-size="26" font-weight="800" font-family="{FONT_SANS}">{stars}</text>
      <text x="20" y="62" fill="#64748b" font-size="10.5" font-weight="700" letter-spacing="1.5" font-family="{FONT_MONO}">STARS</text>

      <!-- Tile 2: Followers -->
      <rect x="218" y="0" width="202" height="84" rx="12" fill="#131624" stroke="#22273d" stroke-width="1.2" />
      <text x="238" y="38" fill="#38bdf8" font-size="26" font-weight="800" font-family="{FONT_SANS}">{followers}</text>
      <text x="238" y="62" fill="#64748b" font-size="10.5" font-weight="700" letter-spacing="1.5" font-family="{FONT_MONO}">FOLLOWERS</text>

      <!-- Tile 3: Contributions -->
      <rect x="0" y="98" width="202" height="84" rx="12" fill="#131624" stroke="#22273d" stroke-width="1.2" />
      <text x="20" y="136" fill="#34d399" font-size="26" font-weight="800" font-family="{FONT_SANS}">{contribs}</text>
      <text x="20" y="160" fill="#64748b" font-size="10.5" font-weight="700" letter-spacing="1.5" font-family="{FONT_MONO}">CONTRIBUTIONS</text>

      <!-- Tile 4: Day Streak -->
      <rect x="218" y="98" width="202" height="84" rx="12" fill="#131624" stroke="#22273d" stroke-width="1.2" />
      <text x="238" y="136" fill="#fbbf24" font-size="26" font-weight="800" font-family="{FONT_SANS}">{current_streak}d <tspan fill="#64748b" font-size="13" font-weight="600">/ {best_streak}d best</tspan></text>
      <text x="238" y="160" fill="#64748b" font-size="10.5" font-weight="700" letter-spacing="1.5" font-family="{FONT_MONO}">DAY STREAK</text>
    </g>

    <text x="420" y="318" fill="#475569" font-size="10" font-weight="600" text-anchor="end" font-family="{FONT_MONO}">lostdiscipleakaza.github.io</text>
  </g>
</svg>
"""


def build_repo_card_svg(idx_num, repo):
    card_label = f"CARD 0{idx_num}"
    rname = html.escape(repo["name"])
    lines = wrap_text(repo["description"], max_chars=46, max_lines=2)
    lang = repo["language"] or "Code"
    lcol = LANG_COLORS.get(lang, "#818cf8")
    stars = repo["stars"]
    forks = repo["forks"]
    pill_w = max(68, 28 + len(lang) * 7)

    desc_svg = "\n".join(
        f'  <text x="24" y="{80 + i * 18}" fill="#94a3b8" font-size="12.5" font-family="{FONT_SANS}">{html.escape(line)}</text>'
        for i, line in enumerate(lines)
    )

    return f"""<svg width="100%" viewBox="0 0 420 156" xmlns="http://www.w3.org/2000/svg">
  <defs>
{HOLO_GRAD_DEF}
  </defs>
  <rect x="1.5" y="1.5" width="417" height="153" rx="14" fill="url(#cardBg)" stroke="url(#holoGrad)" stroke-width="1.6" />
  <text x="24" y="30" fill="#64748b" font-size="10" font-weight="700" letter-spacing="1.8" font-family="{FONT_MONO}">{card_label}</text>
  <text x="24" y="56" fill="#f8fafc" font-size="18" font-weight="700" font-family="{FONT_SANS}">{rname}</text>
{desc_svg}
  <g transform="translate(24, 122)">
    <path d="M8 .25a.75.75 0 0 1 .673.418l1.882 3.815 4.21.612a.75.75 0 0 1 .416 1.279l-3.046 2.97.719 4.192a.751.751 0 0 1-1.088.791L8 12.347l-3.766 1.98a.75.75 0 0 1-1.088-.79l.72-4.194L.818 6.374a.75.75 0 0 1 .416-1.28l4.21-.611L7.327.668A.75.75 0 0 1 8 .25Z" fill="#94a3b8" transform="scale(0.85)" />
    <text x="18" y="10.5" fill="#94a3b8" font-size="12" font-weight="600" font-family="{FONT_MONO}">{stars}</text>
    <path d="M5 5.372v.878c0 .414.336.75.75.75h4.5a.75.75 0 0 0 .75-.75v-.878a2.25 2.25 0 1 1 1.5 0v.878a2.25 2.25 0 0 1-2.25 2.25h-1.5v2.128a2.251 2.251 0 1 1-1.5 0V8.5h-1.5A2.25 2.25 0 0 1 3.5 6.25v-.878a2.25 2.25 0 1 1 1.5 0ZM5 3.25a.75.75 0 1 0-1.5 0 .75.75 0 0 0 1.5 0Zm6.75.75a.75.75 0 1 0 0-1.5.75.75 0 0 0 0 1.5Zm-3 8.75a.75.75 0 1 0-1.5 0 .75.75 0 0 0 1.5 0Z" fill="#94a3b8" transform="translate(46, 0) scale(0.85)" />
    <text x="64" y="10.5" fill="#94a3b8" font-size="12" font-weight="600" font-family="{FONT_MONO}">{forks}</text>
    <rect x="96" y="-2" width="{pill_w}" height="18" rx="9" fill="#181c2e" stroke="#2a304d" stroke-width="1" />
    <circle cx="109" cy="7" r="3.5" fill="{lcol}" />
    <text x="119" y="10.5" fill="#e2e8f0" font-size="11" font-weight="600" font-family="{FONT_SANS}">{html.escape(lang)}</text>
  </g>
</svg>
"""


def build_powers_svg(top_langs):
    rows_svg = []
    bar_max_w = 540
    for idx, (lname, pct, lcol) in enumerate(top_langs[:5]):
        y = 64 + idx * 32
        fill_w = max(18, round(bar_max_w * (pct / 100.0)))
        rows_svg.append(
            f'  <g transform="translate(28, {y})">\n'
            f'    <rect x="0" y="-11" width="14" height="14" rx="3.5" fill="{lcol}" />\n'
            f'    <text x="24" y="0" fill="#e2e8f0" font-size="13.5" font-weight="600" font-family="{FONT_SANS}">{html.escape(lname)}</text>\n'
            f'    <rect x="175" y="-10" width="{bar_max_w}" height="12" rx="6" fill="#1a1e2e" />\n'
            f'    <rect x="175" y="-10" width="{fill_w}" height="12" rx="6" fill="{lcol}" />\n'
            f'    <text x="798" y="0" fill="#94a3b8" font-size="12.5" font-weight="600" text-anchor="end" font-family="{FONT_MONO}">{pct}%</text>\n'
            f'  </g>'
        )

    height = 68 + max(1, len(top_langs[:5])) * 32 + 16
    return f"""<svg width="100%" viewBox="0 0 854 {height}" xmlns="http://www.w3.org/2000/svg">
  <defs>
{HOLO_GRAD_DEF}
  </defs>
  <rect x="1.5" y="1.5" width="851" height="{height - 3}" rx="16" fill="url(#cardBg)" stroke="url(#holoGrad)" stroke-width="1.6" />
  <text x="28" y="34" fill="#64748b" font-size="10.5" font-weight="700" letter-spacing="2" font-family="{FONT_MONO}">POWERS</text>
{chr(10).join(rows_svg)}
</svg>
"""


def build_season_svg(days, current_streak, best_streak, contribs):
    last_182 = days[-182:] if len(days) >= 182 else days
    while len(last_182) < 182:
        last_182 = [("", 0)] + last_182

    palette = {
        0: "#171a29",
        1: "#5b21b6",
        2: "#7c3aed",
        3: "#38bdf8",
        4: "#34d399",
    }

    cells = []
    start_x = 28
    start_y = 58
    size = 15
    gap = 4
    for i, (_, lvl) in enumerate(last_182):
        col = i // 7
        row = i % 7
        x = start_x + col * (size + gap)
        y = start_y + row * (size + gap)
        color = palette.get(lvl, "#171a29")
        cells.append(f'  <rect x="{x}" y="{y}" width="{size}" height="{size}" rx="3.5" fill="{color}" />')

    return f"""<svg width="100%" viewBox="0 0 854 222" xmlns="http://www.w3.org/2000/svg">
  <defs>
{HOLO_GRAD_DEF}
  </defs>
  <rect x="1.5" y="1.5" width="851" height="219" rx="16" fill="url(#cardBg)" stroke="url(#holoGrad)" stroke-width="1.6" />
  <text x="28" y="34" fill="#64748b" font-size="10.5" font-weight="700" letter-spacing="2" font-family="{FONT_MONO}">SEASON · 26 WEEKS</text>

  <!-- 26-Week Heatmap Grid -->
{chr(10).join(cells)}

  <!-- Right Streak Summary -->
  <g transform="translate(566, 68)">
    <text x="0" y="0" fill="#64748b" font-size="10" font-weight="700" letter-spacing="1.6" font-family="{FONT_MONO}">CURRENT STREAK</text>
    <text x="0" y="22" fill="#f8fafc" font-size="18" font-weight="700" font-family="{FONT_SANS}">{current_streak} days</text>

    <text x="0" y="54" fill="#64748b" font-size="10" font-weight="700" letter-spacing="1.6" font-family="{FONT_MONO}">BEST STREAK</text>
    <text x="0" y="76" fill="#38bdf8" font-size="18" font-weight="700" font-family="{FONT_SANS}">{best_streak} days</text>

    <text x="0" y="108" fill="#64748b" font-size="10" font-weight="700" letter-spacing="1.6" font-family="{FONT_MONO}">CONTRIBUTIONS THIS YEAR</text>
    <text x="0" y="130" fill="#34d399" font-size="20" font-weight="800" font-family="{FONT_SANS}">{contribs}</text>
  </g>
</svg>
"""


def select_featured_repos(own_repos):
    preferred = ["HawkEyes", "Sentrix", "ASCII-Rendering-Engine", "chess-website"]
    by_name = {r["name"]: r for r in own_repos}
    chosen = [by_name[name] for name in preferred if name in by_name]
    for r in own_repos:
        if len(chosen) >= 4:
            break
        if r["name"] != USERNAME and r not in chosen:
            chosen.append(r)
    return chosen[:4]


def update_stats_svg(contribs=None, repos=None, followers=None):
    svg_path = "stats.svg"
    if not os.path.exists(svg_path):
        return
    with open(svg_path, "r", encoding="utf-8") as f:
        content = f.read()

    if contribs is not None:
        content = re.sub(
            r'(Total Contributions:</text>\s*<text[^>]*>)\d+\+?(</text>)',
            rf'\g<1>{contribs}\g<2>',
            content,
        )
    if repos is not None:
        content = re.sub(
            r'(Public Repositories:</text>\s*<text[^>]*>)\d+(</text>)',
            rf'\g<1>{repos}\g<2>',
            content,
        )
    if followers is not None:
        content = re.sub(
            r'(Followers / Community:</text>\s*<text[^>]*>)\d+(</text>)',
            rf'\g<1>{followers}\g<2>',
            content,
        )

    with open(svg_path, "w", encoding="utf-8") as f:
        f.write(content)
    print("Updated stats.svg successfully")


def update_3d_svg(contribs=None):
    if contribs is None:
        return
    svg_path = os.path.join("profile-3d-contrib", "profile-custom-gitblock.svg")
    if not os.path.exists(svg_path):
        return
    with open(svg_path, "r", encoding="utf-8") as f:
        content = f.read()

    content = re.sub(
        r'(<text style="font-size: 32px; font-weight: bold;" x="384" y="830" text-anchor="end" class="fill-strong">)\d+(</text><text style="font-size: 24px;" x="394" y="830" text-anchor="start" class="fill-fg">contributions</text>)',
        rf'\g<1>{contribs}\g<2>',
        content,
    )

    with open(svg_path, "w", encoding="utf-8") as f:
        f.write(content)
    print("Updated 3D SVG successfully")


def generate_holo_skins(data):
    os.makedirs("skins", exist_ok=True)
    current_streak, best_streak = compute_streaks(data["days"])
    top_langs = get_top_languages(data["lang_totals"], limit=5)
    contribs = data["contribs"] or 0

    with open(os.path.join("skins", "holo-hero.svg"), "w", encoding="utf-8") as f:
        f.write(build_holo_hero_svg(data, current_streak, best_streak, top_langs))

    featured = select_featured_repos(data["own_repos"])
    for idx, repo in enumerate(featured, start=1):
        with open(os.path.join("skins", f"card-0{idx}.svg"), "w", encoding="utf-8") as f:
            f.write(build_repo_card_svg(idx, repo))

    with open(os.path.join("skins", "powers.svg"), "w", encoding="utf-8") as f:
        f.write(build_powers_svg(top_langs))

    with open(os.path.join("skins", "season.svg"), "w", encoding="utf-8") as f:
        f.write(build_season_svg(data["days"], current_streak, best_streak, contribs))

    print(
        f"Generated Holo Skin SVGs (contribs={contribs}, stars={data['total_stars']}, "
        f"followers={data['followers']}, repos={data['public_repos']}, streak={current_streak}/{best_streak})"
    )


def main():
    data = collect_profile_data()
    contribs = data["contribs"]
    repos = data["public_repos"]
    followers = data["followers"]

    print(f"Stats fetched: contribs={contribs}, repos={repos}, followers={followers}")
    if contribs or repos or followers:
        update_stats_svg(contribs, repos, followers)
    if contribs:
        update_3d_svg(contribs)
    generate_holo_skins(data)


if __name__ == "__main__":
    main()
