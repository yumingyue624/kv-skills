"""Offline unit tests for pr_context.py and review_feedback.py."""

import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import pr_context  # noqa: E402
import review_feedback  # noqa: E402


class TestPrContext(unittest.TestCase):
    def test_scan_filters_authors_and_emits_jsonl(self):
        fake_prs = [
            {
                "number": 10,
                "title": "Skip bot PR",
                "html_url": "https://github.com/org/repo/pull/10",
                "body": "",
                "user": {"login": "Build-Bot", "id": 1},
                "state": "open",
                "created_at": "2026-12-30T10:00:00Z",
                "base": {"ref": "develop", "sha": "base10"},
                "head": {"sha": "head10"},
            },
            {
                "number": 11,
                "title": "Fix kv offset",
                "html_url": "https://github.com/org/repo/pull/11",
                "body": "desc",
                "user": {"login": "alice", "id": 2},
                "state": "open",
                "created_at": "2026-12-29T10:00:00Z",
                "base": {"ref": "develop", "sha": "base11"},
                "head": {"sha": "head11"},
            },
        ]

        def fake_github(endpoint, *, paginate=False):
            if endpoint == "user":
                return {"login": "reviewer", "id": 99}
            if endpoint.startswith("repos/org/repo/pulls?state=open"):
                return fake_prs
            if endpoint.startswith("repos/org/repo/pulls/11/reviews"):
                return []
            if endpoint.startswith("repos/org/repo/pulls/11/comments"):
                return [
                    {
                        "id": 500,
                        "body": "Looks off",
                        "user": {"login": "reviewer", "id": 99},
                        "path": "kv_offset_map.cc",
                        "line": 42,
                    }
                ]
            if endpoint.startswith("repos/org/repo/issues/11/comments"):
                return []
            raise AssertionError(f"Unexpected endpoint: {endpoint}")

        buf = io.StringIO()
        with mock.patch.object(pr_context, "github", side_effect=fake_github), redirect_stdout(buf):
            rc = pr_context.scan(
                "org/repo",
                [],
                datetime(2026, 12, 31, 0, 0, tzinfo=timezone.utc),
                excluded_authors=["build-bot"],
            )

        self.assertEqual(rc, 0)
        lines = [json.loads(line) for line in buf.getvalue().splitlines()]
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0]["author_skips"], [10])
        self.assertEqual(lines[1]["number"], 11)
        self.assertTrue(lines[1]["inline"][0]["mine"])

    def test_scan_allowlist_and_exclude_override(self):
        fake_prs = [
            {
                "number": 20,
                "title": "Other UCM module",
                "html_url": "https://github.com/org/repo/pull/20",
                "body": "",
                "user": {"login": "unrelated-dev", "id": 1},
                "state": "open",
                "created_at": "2026-12-30T10:00:00Z",
                "base": {"ref": "develop", "sha": "b20"},
                "head": {"sha": "h20"},
            },
            {
                "number": 21,
                "title": "My own kvclient PR",
                "html_url": "https://github.com/org/repo/pull/21",
                "body": "",
                "user": {"login": "yumingyue624", "id": 2},
                "state": "open",
                "created_at": "2026-12-30T09:00:00Z",
                "base": {"ref": "develop", "sha": "b21"},
                "head": {"sha": "h21"},
            },
            {
                "number": 22,
                "title": "KVClient member PR",
                "html_url": "https://github.com/org/repo/pull/22",
                "body": "",
                "user": {"login": "aisakaki", "id": 3},
                "state": "open",
                "created_at": "2026-12-30T08:00:00Z",
                "base": {"ref": "develop", "sha": "b22"},
                "head": {"sha": "h22"},
            },
        ]

        def fake_github(endpoint, *, paginate=False):
            if endpoint == "user":
                return {"login": "yumingyue624", "id": 2}
            if endpoint.startswith("repos/org/repo/pulls?state=open"):
                return fake_prs
            if endpoint.startswith("repos/org/repo/pulls/22/"):
                return []
            if endpoint.startswith("repos/org/repo/issues/22/"):
                return []
            raise AssertionError(f"Unexpected endpoint: {endpoint}")

        buf = io.StringIO()
        with mock.patch.object(pr_context, "github", side_effect=fake_github), redirect_stdout(buf):
            rc = pr_context.scan(
                "org/repo",
                [],
                datetime(2026, 12, 31, 0, 0, tzinfo=timezone.utc),
                included_authors=["aisakaki", "yumingyue624"],
                excluded_authors=["yumingyue624"],
            )

        self.assertEqual(rc, 0)
        lines = [json.loads(line) for line in buf.getvalue().splitlines()]
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0]["total"], 3)
        self.assertEqual(lines[0]["matched"], 1)
        self.assertEqual(lines[0]["author_skips"], [21])
        self.assertEqual(lines[0]["non_allowlist_skips"], [20])
        self.assertEqual(lines[1]["number"], 22)


class TestReviewFeedback(unittest.TestCase):
    def test_tracks_my_inline_outcome_replies_and_subsequent_commits(self):
        fake_pr = {
            "number": 1980,
            "title": "Add KVClient offset mapping",
            "html_url": "https://github.com/org/repo/pull/1980",
            "user": {"login": "yumingyue624", "id": 10},
            "state": "closed",
            "merged_at": "2026-12-20T12:00:00Z",
            "updated_at": "2026-12-20T12:00:00Z",
            "head": {"sha": "sha_after"},
        }

        def fake_github(endpoint, *, paginate=False):
            if endpoint == "repos/org/repo/pulls/1980":
                return fake_pr
            if endpoint.startswith("repos/org/repo/pulls/1980/reviews"):
                return [
                    {
                        "id": 1,
                        "state": "COMMENTED",
                        "body": "Copilot insufficient quota",
                        "user": {"login": "copilot-pull-request-reviewer[bot]", "id": 777},
                    }
                ]
            if endpoint.startswith("repos/org/repo/pulls/1980/comments"):
                return [
                    {
                        "id": 100,
                        "body": "exists_async included alignment padding",
                        "path": "kv_semantics/src/common/layout/kv_offset_map.cc",
                        "line": 58,
                        "commit_id": "sha_before",
                        "created_at": "2026-12-19T10:00:00Z",
                        "html_url": "https://github.com/org/repo/pull/1980#discussion_r100",
                        "user": {"login": "SuperMarioYL", "id": 42},
                    },
                    {
                        "id": 101,
                        "in_reply_to_id": 100,
                        "body": "Fixed, now returns logical slice byte sum.",
                        "path": "kv_semantics/src/common/layout/kv_offset_map.cc",
                        "created_at": "2026-12-19T15:00:00Z",
                        "user": {"login": "yumingyue624", "id": 10},
                    },
                    {
                        "id": 200,
                        "body": "Do not expose offsetAlignmentBytes as public config.",
                        "path": "kv_semantics/include/kv_types.h",
                        "created_at": "2026-12-19T11:00:00Z",
                        "user": {"login": "nrj868", "id": 20},
                    },
                ]
            if endpoint.startswith("repos/org/repo/issues/1980/comments"):
                return []
            if endpoint.startswith("repos/org/repo/pulls/1980/commits"):
                return [
                    {
                        "sha": "sha_before",
                        "commit": {
                            "message": "Initial offset mapping",
                            "committer": {"date": "2026-12-19T08:00:00Z"},
                        },
                    },
                    {
                        "sha": "sha_after",
                        "commit": {
                            "message": "Return logical slice byte sum in exists_async",
                            "committer": {"date": "2026-12-19T14:50:00Z"},
                        },
                    },
                ]
            if endpoint == "repos/org/repo/compare/sha_before...sha_after":
                return {
                    "files": [
                        {"filename": "kv_semantics/src/common/layout/kv_offset_map.cc"},
                        {"filename": "kv_semantics/include/kv_types.h"},
                    ]
                }
            raise AssertionError(f"Unexpected endpoint: {endpoint}")

        buf = io.StringIO()
        with (
            mock.patch.object(review_feedback, "github", side_effect=fake_github),
            mock.patch.object(pr_context, "github", side_effect=fake_github),
            redirect_stdout(buf),
        ):
            rc = review_feedback.collect(
                "org/repo",
                [1980],
                datetime(2026, 12, 31, 0, 0, tzinfo=timezone.utc),
                reviewer="SuperMarioYL",
            )

        self.assertEqual(rc, 0)
        rows = [json.loads(line) for line in buf.getvalue().splitlines()]
        self.assertEqual(len(rows), 2)
        fb = rows[1]
        self.assertEqual(len(fb["my_review_outcomes"]), 1)
        outcome = fb["my_review_outcomes"][0]
        self.assertEqual(len(outcome["replies"]), 1)
        self.assertEqual(outcome["replies"][0]["author"], "yumingyue624")
        self.assertEqual(len(outcome["commits_after_comment"]), 1)
        self.assertEqual(outcome["commits_after_comment"][0]["sha"], "sha_after")
        self.assertTrue(outcome["target_file_modified_after"])
        # Bot review should be excluded; nrj868 comment should remain in community_discussions
        self.assertEqual(len(fb["community_discussions"]), 1)
        self.assertEqual(fb["community_discussions"][0]["author"], "nrj868")


if __name__ == "__main__":
    unittest.main()
