"""Refresh the static PR lists from public GitHub records. Requires gh and Python 3.9+."""

import json
import re
import subprocess
from datetime import datetime
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

PAGE = Path(__file__).resolve().parents[1] / "index.html"
AUTHOR = "taoran92"
REPOS = ("paimon", "paimon-rust", "calcite", "flink", "flink-cdc")


def fetch(repo):
    query = f"repo:apache/{repo} author:{AUTHOR} is:pr is:merged"
    result = subprocess.check_output([
        "gh", "api", "-X", "GET", "search/issues", "-f", f"q={query}",
        "-f", "per_page=100", "--paginate", "--slurp",
    ])
    return validate(repo, json.loads(result))


def validate(repo, pages):
    total = pages[0]["total_count"]
    records = {}
    for page in pages:
        if page["incomplete_results"] or page["total_count"] != total:
            raise ValueError(f"Incomplete or changing search results for {repo}")
        for item in page["items"]:
            number = item["number"]
            if (not isinstance(number, int) or number in records
                    or item["html_url"] != f"https://github.com/apache/{repo}/pull/{number}"
                    or item["user"]["login"].lower() != AUTHOR
                    or not item["pull_request"]["merged_at"]):
                raise ValueError(f"Unexpected or repeated PR in {repo}")
            records[number] = item
    if not records or len(records) != total:
        raise ValueError(f"Expected {total} PRs in {repo}, got {len(records)}")
    return records


def automatic_row(item):
    title = re.sub(r"^(?:\[[^\]]+\]\s*)+", "", item["title"]).strip() or item["title"]
    body = item.get("body") or ""
    labels = " ".join(label["name"] for label in item.get("labels", []))
    # Only use an explicit summary. A table can contain several incomparable workloads.
    metric = re.search(r"^Performance summary:[ \t]*(\S[^\r\n]{0,239})\r?$", body, re.M | re.I)
    text = escape(title)
    if metric:
        text = f'<span>{text} <span class="pr-impact">{escape(metric[1])}</span></span>'
    tags = f'{labels} {item["title"]}'.lower()
    if metric or re.search(r"^#+\s+performance\b", body, re.M | re.I) or re.search(r"\bperf(?:ormance)?\b", tags):
        kind = "Performance"
    elif re.search(r"\bdocs?\b|\bdocumentation\b", tags):
        kind = "Docs"
    elif re.search(r"\b(?:fix|bug|bugfix)\b", tags):
        kind = "Fix"
    elif re.search(r"\b(?:feature|add|support)\b", tags):
        kind = "Feature"
    else:
        kind = "Merged"
    month = datetime.strptime(item["pull_request"]["merged_at"][:7], "%Y-%m")
    return f'''                  <li data-auto>
                    <a href="{item['html_url']}"><span class="pr-number">#{item['number']}</span> {text}</a>
                    <span>{kind}</span>
                    <time datetime="{month:%Y-%m}">{month:%b %Y}</time>
                  </li>'''


def replace_once(pattern, replacement, source):
    result, count = re.subn(pattern, lambda _: replacement, source)
    if count != 1:
        raise ValueError(f"Expected one match for {pattern}, got {count}")
    return result


def update_project(block, repo, records):
    # Keep hand-written HTML intact, including benchmark context and formatting.
    start = f'<ul id="{repo}-prs">\n'
    before, rest = block.split(start)
    old, after = rest.split("                </ul>")
    manual = {}
    seen = set()
    for row in re.finditer(r"^ +<li( data-auto)?>.*?</li>", old, re.M | re.S):
        number = int(re.search(rf'href="https://github.com/apache/{repo}/pull/(\d+)"', row[0])[1])
        if number in seen or number not in records:
            raise ValueError(f"Duplicate or missing {repo} PR #{number}")
        seen.add(number)
        if not row[1]:
            manual[number] = row[0]
    if len(seen) != old.count("</li>") or not seen:
        raise ValueError(f"Unrecognized list markup for {repo}")
    ordered = sorted(records.values(), key=lambda pr: (pr["pull_request"]["merged_at"], pr["number"]), reverse=True)
    rendered = "\n".join(manual.get(pr["number"]) or automatic_row(pr) for pr in ordered)
    before = replace_once(r'<span class="pr-count">\d+ PRs</span>',
                          f'<span class="pr-count">{len(records)} PRs</span>', before)
    return before + start + rendered + "\n                </ul>" + after


def render(source, projects, today):
    result = source
    for repo, records in projects.items():
        marker = f'<ul id="{repo}-prs">'
        if result.count(marker) != 1:
            raise ValueError(f"Expected one list for {repo}")
        pos = result.index(marker)
        start = result.rindex("<details>", 0, pos)
        end = result.index("</details>", pos)
        result = result[:start] + update_project(result[start:end], repo, records) + result[end:]
    total = sum(len(records) for records in projects.values())
    result = replace_once(r"\d+ merged PRs across \d+ repositories",
                          f"{total} merged PRs across {len(projects)} repositories", result)
    if result == source:
        return source
    return replace_once(r'<span class="snapshot-date">Updated <time datetime="[^"]+">[^<]+</time></span>',
                        f'<span class="snapshot-date">Updated <time datetime="{today}">{today:%b} {today.day}, {today.year}</time></span>',
                        result)


if __name__ == "__main__":
    projects = {repo: fetch(repo) for repo in REPOS}
    for repo, records in projects.items():
        print(f"{repo}: {len(records)} merged PRs")
    original = PAGE.read_text(encoding="utf-8")
    updated = render(original, projects, datetime.now(ZoneInfo("Asia/Shanghai")).date())
    if updated != original:
        PAGE.write_text(updated, encoding="utf-8")
    else:
        print("Already up to date.")
