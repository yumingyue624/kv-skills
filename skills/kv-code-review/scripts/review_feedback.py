"""Collect historical review outcomes (replies + post-comment commits) and community discussions.

Strictly read-only. Emits JSON Lines for the periodic knowledge-learning & self-evolution loop.
"""

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from itertools import count

from pr_context import API_ERRORS, author, discussion, emit, github, parse_time

DEFAULT_EXCLUDED_BOTS = (
    "copilot-pull-request-reviewer[bot]",
    "github-actions[bot]",
    "dependabot[bot]",
)


def is_bot_login(login, excluded):
    if not login:
        return True
    low = login.lower()
    return low in excluded or low.endswith("[bot]")


def updated_pulls(repo, start, days=30):
    """Fetch PRs updated within [start - days, start] regardless of state."""
    cutoff = start - timedelta(days=days)
    endpoint = f"repos/{repo}/pulls?state=all&sort=updated&direction=desc&per_page=100"
    pulls = {}
    for page in count(1):
        rows = github(f"{endpoint}&page={page}")
        for pr in rows:
            updated = parse_time(pr["updated_at"])
            if updated < cutoff:
                return pulls
            if updated <= start:
                pulls[pr["number"]] = pr
        if len(rows) < 100:
            return pulls


def recent_issues(repo, start, days=30):
    """Fetch non-PR issues updated within [start - days, start] that have comments."""
    cutoff = start - timedelta(days=days)
    since = cutoff.isoformat().replace("+00:00", "Z")
    endpoint = (
        f"repos/{repo}/issues?state=all&sort=updated&direction=desc"
        f"&since={since}&per_page=100"
    )
    items = []
    for item in github(endpoint, paginate=True):
        if "pull_request" in item:
            continue
        if item.get("comments", 0) <= 0:
            continue
        updated = parse_time(item["updated_at"])
        if cutoff <= updated <= start:
            items.append(item)
    return items


def build_inline_threads(inline_comments):
    """Group inline PR comments into root threads with ordered replies."""
    by_id = {c["id"]: c for c in inline_comments if "id" in c}
    roots = {}
    replies = {}
    for c in sorted(inline_comments, key=lambda x: x.get("created_at") or ""):
        parent_id = c.get("in_reply_to_id")
        if parent_id and parent_id in by_id:
            # Walk up to thread root in case of chained replies
            root_id = parent_id
            seen = {c["id"]}
            while by_id.get(root_id, {}).get("in_reply_to_id") in by_id:
                nxt = by_id[root_id]["in_reply_to_id"]
                if nxt in seen:
                    break
                seen.add(nxt)
                root_id = nxt
            replies.setdefault(root_id, []).append(c)
        else:
            roots[c["id"]] = c
            replies.setdefault(c["id"], [])

    threads = []
    for root_id, root in roots.items():
        threads.append({"root": root, "replies": replies.get(root_id, [])})
    return threads


def pr_commits(repo, number):
    rows = github(f"repos/{repo}/pulls/{number}/commits?per_page=100", paginate=True)
    commits = []
    for row in rows:
        commit_info = row.get("commit") or {}
        committer = commit_info.get("committer") or commit_info.get("author") or {}
        commits.append(
            {
                "sha": row.get("sha"),
                "date": committer.get("date"),
                "message": (commit_info.get("message") or "").splitlines()[0]
                if commit_info.get("message")
                else "",
            }
        )
    return commits


def commits_after(commits, base_sha, comment_time):
    """Return commits occurring after base_sha (or after comment_time if base_sha was rebased away)."""
    if base_sha:
        for idx, c in enumerate(commits):
            if c.get("sha") == base_sha:
                return commits[idx + 1 :]
    if not comment_time:
        return []
    anchor = parse_time(comment_time)
    later = []
    for c in commits:
        if c.get("date") and parse_time(c["date"]) > anchor:
            later.append(c)
    return later


def changed_files_between(repo, base_sha, head_sha):
    if not base_sha or not head_sha or base_sha == head_sha:
        return []
    try:
        cmp_data = github(f"repos/{repo}/compare/{base_sha}...{head_sha}")
    except API_ERRORS:
        return []
    return [f.get("filename") for f in (cmp_data.get("files") or []) if f.get("filename")]


def is_mine(item, reviewer_login, viewer_id):
    if viewer_id is not None and item.get("mine") is not None:
        return bool(item["mine"])
    return bool(
        reviewer_login
        and item.get("author")
        and item["author"].lower() == reviewer_login.lower()
    )


def analyze_pr(repo, pr, reviewer_login, viewer_id, excluded_bots):
    number = pr["number"]
    pull = f"repos/{repo}/pulls/{number}"
    reviews = discussion(f"{pull}/reviews", viewer_id)
    inline = discussion(f"{pull}/comments", viewer_id)
    conversation = discussion(f"repos/{repo}/issues/{number}/comments", viewer_id)
    threads = build_inline_threads(inline)

    my_outcomes = []
    community_threads = []
    commits_cache = None

    def get_commits():
        nonlocal commits_cache
        if commits_cache is None:
            commits_cache = pr_commits(repo, number)
        return commits_cache

    head_sha = (pr.get("head") or {}).get("sha")

    # 1. Analyze inline review threads
    for thread in threads:
        root = thread["root"]
        if is_mine(root, reviewer_login, viewer_id):
            later = commits_after(get_commits(), root.get("commit_id"), root.get("created_at"))
            touched_files = (
                changed_files_between(repo, root.get("commit_id"), head_sha) if later else []
            )
            target_path = root.get("path")
            my_outcomes.append(
                {
                    "kind": "inline",
                    "url": root.get("html_url"),
                    "path": target_path,
                    "line": root.get("line") or root.get("original_line"),
                    "commit_id": root.get("commit_id"),
                    "created_at": root.get("created_at"),
                    "body": root.get("body"),
                    "replies": [
                        {
                            "author": r.get("author"),
                            "created_at": r.get("created_at"),
                            "body": r.get("body"),
                        }
                        for r in thread["replies"]
                    ],
                    "commits_after_comment": later,
                    "target_file_modified_after": bool(
                        target_path and target_path in touched_files
                    ),
                }
            )
        elif not is_bot_login(root.get("author"), excluded_bots):
            community_threads.append(
                {
                    "kind": "inline",
                    "url": root.get("html_url"),
                    "path": root.get("path"),
                    "author": root.get("author"),
                    "body": root.get("body"),
                    "replies": [
                        {
                            "author": r.get("author"),
                            "body": r.get("body"),
                        }
                        for r in thread["replies"]
                        if not is_bot_login(r.get("author"), excluded_bots)
                    ],
                }
            )

    # 2. Analyze top-level review summaries with substantive body
    for rev in reviews:
        body = (rev.get("body") or "").strip()
        if not body:
            continue
        if is_mine(rev, reviewer_login, viewer_id):
            later = commits_after(get_commits(), rev.get("commit_id"), rev.get("submitted_at"))
            my_outcomes.append(
                {
                    "kind": "review_body",
                    "url": rev.get("html_url"),
                    "state": rev.get("state"),
                    "commit_id": rev.get("commit_id"),
                    "created_at": rev.get("submitted_at"),
                    "body": body,
                    "replies": [
                        {
                            "author": c.get("author"),
                            "created_at": c.get("created_at"),
                            "body": c.get("body"),
                        }
                        for c in conversation
                        if not is_bot_login(c.get("author"), excluded_bots)
                        and (c.get("created_at") or "") >= (rev.get("submitted_at") or "")
                    ],
                    "commits_after_comment": later,
                }
            )
        elif not is_bot_login(rev.get("author"), excluded_bots):
            community_threads.append(
                {
                    "kind": "review_body",
                    "url": rev.get("html_url"),
                    "author": rev.get("author"),
                    "state": rev.get("state"),
                    "body": body,
                }
            )

    # 3. Substantive conversation comments (non-bot)
    human_conv = [
        {
            "author": c.get("author"),
            "created_at": c.get("created_at"),
            "body": c.get("body"),
            "url": c.get("html_url"),
        }
        for c in conversation
        if (c.get("body") or "").strip() and not is_bot_login(c.get("author"), excluded_bots)
    ]

    return {
        "record_type": "pr_feedback",
        "number": number,
        "title": pr.get("title"),
        "url": pr.get("html_url"),
        "author": author(pr) or None,
        "state": pr.get("state"),
        "merged_at": pr.get("merged_at"),
        "head": head_sha,
        "my_review_outcomes": my_outcomes,
        "community_discussions": community_threads,
        "conversation": human_conv,
    }


def collect(repo, numbers, start, *, days=30, reviewer=None, include_issues=False, excluded_bots=()):
    viewer_login = reviewer
    viewer_id = None
    if not reviewer:
        viewer = github("user")
        viewer_login = viewer.get("login")
        viewer_id = viewer.get("id")
        if not viewer_login or not viewer_id:
            raise RuntimeError("Cannot identify authenticated GitHub user; pass --reviewer LOGIN")

    pulls = dict.fromkeys(numbers) if numbers else updated_pulls(repo, start, days=days)
    excluded = {b.lower() for b in (*DEFAULT_EXCLUDED_BOTS, *excluded_bots)}

    emit(
        {
            "record_type": "meta",
            "repo": repo,
            "reviewer": viewer_login,
            "reviewer_id": viewer_id,
            "start": start.isoformat(),
            "days": days,
            "pr_count": len(pulls),
            "include_issues": include_issues,
        }
    )

    failed = False
    for number, pr in pulls.items():
        try:
            if pr is None:
                pr = github(f"repos/{repo}/pulls/{number}")
            record = analyze_pr(repo, pr, viewer_login, viewer_id, excluded)
            if (
                record["my_review_outcomes"]
                or record["community_discussions"]
                or record["conversation"]
            ):
                emit(record)
        except API_ERRORS as exc:
            emit({"record_type": "error", "number": number, "error": str(exc)})
            failed = True

    if include_issues and not numbers:
        try:
            for issue in recent_issues(repo, start, days=days):
                num = issue["number"]
                comments = discussion(f"repos/{repo}/issues/{num}/comments", viewer_id)
                human_comments = [
                    {
                        "author": c.get("author"),
                        "created_at": c.get("created_at"),
                        "body": c.get("body"),
                        "url": c.get("html_url"),
                    }
                    for c in comments
                    if (c.get("body") or "").strip()
                    and not is_bot_login(c.get("author"), excluded)
                ]
                if human_comments:
                    emit(
                        {
                            "record_type": "issue_feedback",
                            "number": num,
                            "title": issue.get("title"),
                            "url": issue.get("html_url"),
                            "author": (issue.get("user") or {}).get("login"),
                            "state": issue.get("state"),
                            "body": issue.get("body"),
                            "comments": human_comments,
                        }
                    )
        except API_ERRORS as exc:
            emit({"record_type": "error", "scope": "issues", "error": str(exc)})
            failed = True

    return int(failed)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", metavar="OWNER/REPO")
    parser.add_argument("numbers", type=int, nargs="*", help="Optional specific PR numbers")
    parser.add_argument("--days", type=int, default=30, help="Lookback window in days (default: 30)")
    parser.add_argument(
        "--reviewer",
        help="GitHub login whose historical review outcomes to track (defaults to authenticated user)",
    )
    parser.add_argument(
        "--include-issues",
        action="store_true",
        help="Also collect non-PR issue discussions updated within the window",
    )
    parser.add_argument(
        "--exclude-bot",
        action="append",
        default=[],
        metavar="LOGIN",
        help="Additional bot login to exclude from community discussions",
    )
    parser.add_argument("--at", type=parse_time, help="Window end time in ISO-8601 UTC")
    args = parser.parse_args(argv)

    if not re.fullmatch(r"[a-zA-Z0-9-]+/(?!\.{1,2}$)[a-zA-Z0-9_.-]+", args.repo):
        parser.error("Expected OWNER/REPO")
    if args.days < 1:
        parser.error("--days must be positive")
    if any(n < 1 for n in args.numbers):
        parser.error("PR numbers must be positive")

    start = args.at or datetime.now(timezone.utc)
    try:
        return collect(
            args.repo,
            args.numbers,
            start,
            days=args.days,
            reviewer=args.reviewer,
            include_issues=args.include_issues,
            excluded_bots=args.exclude_bot,
        )
    except API_ERRORS as exc:
        sys.exit(f"Cannot collect review feedback: {exc}")


if __name__ == "__main__":
    sys.exit(main())
