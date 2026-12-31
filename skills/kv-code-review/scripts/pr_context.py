"""Read GitHub PRs and full discussions as JSON Lines. Strictly read-only (never posts)."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from itertools import count

API_ERRORS = (
    OSError,
    RuntimeError,
    subprocess.TimeoutExpired,
    urllib.error.URLError,
    KeyError,
    ValueError,
)

COMMENT_FIELDS = (
    "id",
    "state",
    "body",
    "html_url",
    "path",
    "line",
    "original_line",
    "side",
    "commit_id",
    "pull_request_review_id",
    "in_reply_to_id",
    "submitted_at",
    "created_at",
    "updated_at",
)


def _github_via_gh(endpoint, *, paginate=False):
    cmd = ["gh", "api", "--hostname", "github.com", "--method", "GET", endpoint]
    if paginate:
        cmd.extend(["--paginate", "--slurp"])
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=False)
    if result.returncode:
        raise RuntimeError(f"{endpoint}: {result.stderr.strip() or 'gh api failed'}")
    data = json.loads(result.stdout)
    return [row for page in data for row in page] if paginate else data


def _next_link(link_header):
    if not link_header:
        return None
    for part in link_header.split(","):
        pieces = [p.strip() for p in part.split(";")]
        if len(pieces) >= 2 and pieces[1] == 'rel="next"':
            url = pieces[0]
            if url.startswith("<") and url.endswith(">"):
                return url[1:-1]
    return None


def _github_via_urllib(endpoint, *, paginate=False):
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "kv-code-review-skill",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    url = f"https://api.github.com/{endpoint.lstrip('/')}"
    rows = []
    while url:
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
                next_url = _next_link(resp.headers.get("Link")) if paginate else None
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"{endpoint}: HTTP {exc.code} {detail[:240]}") from exc

        if not paginate:
            return payload
        if not isinstance(payload, list):
            raise RuntimeError(f"{endpoint}: expected list page")
        rows.extend(payload)
        url = next_url
    return rows


def github(endpoint, *, paginate=False):
    if shutil.which("gh"):
        return _github_via_gh(endpoint, paginate=paginate)
    return _github_via_urllib(endpoint, paginate=paginate)


def parse_time(value):
    instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if instant.tzinfo is None:
        raise ValueError("Include a UTC offset or Z")
    return instant.astimezone(timezone.utc)


def recent_pulls(repo, start, days=14, state="open"):
    """Stop paging at the cutoff. Key by PR number in case a page shifts."""
    cutoff = start - timedelta(days=days)
    endpoint = f"repos/{repo}/pulls?state={state}&sort=created&direction=desc&per_page=100"
    pulls = {}
    for page in count(1):
        rows = github(f"{endpoint}&page={page}")
        for pr in rows:
            created = parse_time(pr["created_at"])
            if created < cutoff:
                return pulls
            if created <= start and (state == "all" or pr["state"] == state):
                pulls[pr["number"]] = pr
        if len(rows) < 100:
            return pulls


def discussion(endpoint, viewer_id):
    comments = []
    for item in github(f"{endpoint}?per_page=100", paginate=True):
        user = item.get("user") or {}
        comment = {key: item[key] for key in COMMENT_FIELDS if key in item}
        comment["author"] = user.get("login")
        comment["mine"] = (
            user["id"] == viewer_id if (viewer_id is not None and user.get("id")) else None
        )
        comments.append(comment)
    return comments


def author(pr):
    return (pr.get("user") or {}).get("login") or ""


def context(repo, pr, viewer_id):
    number = pr["number"]
    pull = f"repos/{repo}/pulls/{number}"
    return {
        "number": number,
        "title": pr["title"],
        "url": pr.get("html_url"),
        "body": pr.get("body"),
        "author": author(pr) or None,
        "state": pr["state"],
        "merged_at": pr.get("merged_at"),
        "target": pr["base"]["ref"],
        "base": pr["base"]["sha"],
        "head": pr["head"]["sha"],
        "reviews": discussion(f"{pull}/reviews", viewer_id),
        "inline": discussion(f"{pull}/comments", viewer_id),
        "conversation": discussion(f"repos/{repo}/issues/{number}/comments", viewer_id),
    }


def emit(row):
    print(json.dumps(row, ensure_ascii=False), flush=True)


def _load_authors_file(path):
    logins = []
    with open(path, "r", encoding="utf-8") as fh:
        for raw in fh:
            line = raw.split("#", 1)[0].strip()
            if line:
                logins.append(line)
    return logins


def scan(
    repo,
    numbers,
    start,
    *,
    days=14,
    state="open",
    included_authors=(),
    excluded_authors=(),
):
    viewer = github("user")
    if not viewer.get("login") or not viewer.get("id"):
        raise RuntimeError("Cannot identify the authenticated GitHub user")

    pulls = dict.fromkeys(numbers) if numbers else recent_pulls(repo, start, days=days, state=state)
    included = {login.lower() for login in included_authors}
    excluded = {login.lower() for login in excluded_authors}

    author_skips = []
    non_allowlist_skips = []
    for n, pr in list(pulls.items()):
        if not pr:
            continue
        login = author(pr).lower()
        if login in excluded:
            author_skips.append(n)
            del pulls[n]
        elif included and login not in included:
            non_allowlist_skips.append(n)
            del pulls[n]

    emit(
        {
            "repo": repo,
            "viewer": viewer["login"],
            "viewer_id": viewer["id"],
            "start": start.isoformat(),
            "days": days,
            "state": state,
            "total": len(pulls) + len(author_skips) + len(non_allowlist_skips),
            "matched": len(pulls),
            "author_allowlist": sorted(included),
            "non_allowlist_skips": non_allowlist_skips,
            "author_skips": author_skips,
        }
    )

    failed = False
    for number, pr in pulls.items():
        try:
            if pr is None:
                pr = github(f"repos/{repo}/pulls/{number}")
            elif (excluded or included) and not author(pr):
                raise RuntimeError("Missing PR author in the batch listing")
            emit(context(repo, pr, viewer["id"]))
        except API_ERRORS as exc:
            emit({"number": number, "error": str(exc)})
            failed = True
    return int(failed)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", metavar="OWNER/REPO")
    parser.add_argument(
        "numbers", type=int, nargs="*", help="PRs to read instead of scanning recent PRs"
    )
    parser.add_argument("--days", type=int, default=14, help="Lookback window in days (default: 14)")
    parser.add_argument(
        "--state", choices=("open", "closed", "all"), default="open", help="PR state for batch scans"
    )
    parser.add_argument("--at", type=parse_time, help="Batch start, e.g. 2026-12-31T08:00:00Z")
    parser.add_argument(
        "--include-author",
        action="append",
        default=[],
        metavar="LOGIN",
        help="Only include PRs by this author in batch scans (repeatable)",
    )
    parser.add_argument(
        "--include-authors-file",
        metavar="PATH",
        help="Path to a newline-delimited author allowlist file (# comments allowed)",
    )
    parser.add_argument(
        "--exclude-author",
        action="append",
        default=[],
        metavar="LOGIN",
        help="Skip this author in batch scans (repeatable; overrides allowlist)",
    )
    args = parser.parse_args(argv)

    if not re.fullmatch(r"[a-zA-Z0-9-]+/(?!\.{1,2}$)[a-zA-Z0-9_.-]+", args.repo):
        parser.error("Expected OWNER/REPO")
    if args.days < 1:
        parser.error("--days must be positive")
    if any(n < 1 for n in args.numbers):
        parser.error("PR numbers must be positive")
    if args.numbers and (
        args.at or args.exclude_author or args.include_author or args.include_authors_file
    ):
        parser.error("Author filters and --at only apply to batch scans")

    included_authors = list(args.include_author)
    if args.include_authors_file:
        try:
            included_authors.extend(_load_authors_file(args.include_authors_file))
        except OSError as exc:
            parser.error(f"Cannot read --include-authors-file: {exc}")

    if any(not re.fullmatch(r"[^@\s]+", name) for name in (*args.exclude_author, *included_authors)):
        parser.error("Use one login per author entry, without @")

    start = args.at or datetime.now(timezone.utc)
    try:
        return scan(
            args.repo,
            args.numbers,
            start,
            days=args.days,
            state=args.state,
            included_authors=included_authors,
            excluded_authors=args.exclude_author,
        )
    except API_ERRORS as exc:
        sys.exit(f"Cannot collect PR context: {exc}")


if __name__ == "__main__":
    sys.exit(main())
