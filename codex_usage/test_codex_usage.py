import json
import shutil
import subprocess
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

from codex_usage import estimate_cost, latest_quota, parse_quota, scan_history, scan_stats


def event(stamp, kind, payload):
    return {"timestamp": stamp, "type": kind, "payload": payload}


class UsageTests(unittest.TestCase):
    def test_history_reads_compressed_sessions_and_archives(self):
        if shutil.which("zstd") is None:
            self.skipTest("zstd is not installed")

        with tempfile.TemporaryDirectory() as directory:
            codex_home = Path(directory) / ".codex"
            sessions = codex_home / "sessions"
            archived = codex_home / "archived_sessions"
            records = (
                (sessions / "2026/06/10/rollout-2026-06-10-test.jsonl.zst", "2026-06-10T12:00:00Z", 100),
                (archived / "rollout-2026-06-11-test.jsonl.zst", "2026-06-11T12:00:00Z", 200),
            )
            for path, stamp, inputs in records:
                path.parent.mkdir(parents=True, exist_ok=True)
                rows = [
                    event(stamp, "turn_context", {"model": "gpt-test"}),
                    event(stamp, "event_msg", {"type": "token_count", "info": {
                        "last_token_usage": {"input_tokens": inputs, "cached_input_tokens": 10,
                                              "output_tokens": 20}}}),
                ]
                with path.open("wb") as output:
                    subprocess.run(["zstd", "-q", "-c"], input="".join(
                        json.dumps(row) + "\n" for row in rows).encode(), stdout=output, check=True)

            with patch("codex_usage.SESSIONS_DIR", sessions):
                history = scan_history(root=sessions, today=date(2026, 6, 11), days=2)

        self.assertEqual([day["input"] for day in history["days"]], [100, 200])

    def test_repeated_total_does_not_duplicate_usage(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "rollout-test.jsonl"
            usage = {"input_tokens": 100, "cached_input_tokens": 40, "output_tokens": 10}
            rows = [
                event("2026-11-07T10:00:00Z", "turn_context", {"model": "gpt-6.1-terra"}),
                event("2026-11-07T10:01:00Z", "event_msg", {"type": "token_count", "info": {
                    "last_token_usage": usage, "total_token_usage": usage}}),
                event("2026-11-07T10:02:00Z", "event_msg", {"type": "token_count", "info": {
                    "last_token_usage": usage, "total_token_usage": usage}}),
                event("2026-11-07T10:03:00Z", "event_msg", {"type": "token_count", "info": {
                    "last_token_usage": usage}}),
            ]
            path.write_text("".join(json.dumps(row) + "\n" for row in rows))
            stats = scan_stats(root, today=date(2026, 11, 7))["today"]
            history = scan_history(root, today=date(2026, 11, 7), days=1)["days"][0]
            for result in (stats, history):
                self.assertEqual((result["input"], result["cached"], result["output"]), (200, 80, 20))
                self.assertAlmostEqual(result["cost"], 0.000224)

    def test_quota(self):
        row = event("2026-06-18T10:00:00Z", "event_msg", {"type": "token_count", "rate_limits": {
            "primary": {"used_percent": 42, "window_minutes": 300, "resets_at": 3600},
            "secondary": {"used_percent": 7, "window_minutes": 10080, "resets_at": 86400},
            "plan_type": "plus"}})
        quota = parse_quota(row, now=0)
        self.assertEqual((quota["primary"]["used"], quota["primary"]["remaining"]), (42, 20))
        self.assertEqual(quota["primary"]["minutes"], 300)
        self.assertEqual(quota["plan"], "plus")

    def test_week_only_quota(self):
        row = event("2026-07-14T11:37:10Z", "event_msg", {"type": "token_count", "rate_limits": {
            "primary": {"used_percent": 42, "window_minutes": 10080, "resets_at": 86400},
            "secondary": None}})
        quota = parse_quota(row, now=0)
        self.assertEqual((quota["primary"]["used"], quota["primary"]["minutes"]), (42, 10080))
        self.assertEqual(quota["secondary"]["minutes"], 0)

    def test_api_equivalent_cost(self):
        usage = {"input": 1_000_000, "cached": 400_000, "output": 100_000}
        self.assertAlmostEqual(estimate_cost("gpt-5.4-mini", usage), 0.93)
        self.assertAlmostEqual(estimate_cost("gpt-5.6-sol", usage), 10.9)
        self.assertAlmostEqual(estimate_cost("gpt-5.6-terra-2026-06-26", usage), 4.36)
        self.assertAlmostEqual(estimate_cost("gpt-5.6-luna", usage), 0.436)
        self.assertAlmostEqual(estimate_cost("gpt-6-astra", usage), 20.3)
        self.assertAlmostEqual(estimate_cost("gpt-6-sol-2026-09-22", usage), 4.06)
        self.assertAlmostEqual(estimate_cost("gpt-6.1-terra", usage), 1.99)
        self.assertAlmostEqual(estimate_cost("gpt-6-luna", usage), 0.203)
        self.assertIsNone(estimate_cost("unknown", usage))

    def test_gpt_6_3_astra_launch_and_long_context(self):
        usage = {"input": 272_000, "cached": 40_000, "output": 10_000}
        before = datetime(2026, 12, 10, 23, 59, 59, tzinfo=timezone.utc)
        launch = datetime(2026, 12, 11, tzinfo=timezone.utc)
        self.assertIsNone(estimate_cost("gpt-6.3-astra", usage, before))
        self.assertAlmostEqual(estimate_cost("gpt-6.3-astra", usage, launch), 2.272)
        usage["input"] = 272_001
        self.assertAlmostEqual(estimate_cost("gpt-6.3-astra", usage, launch), 4.344016)

    def test_historical_gpt_5_6_prices(self):
        usage = {"input": 100_000, "cached": 40_000, "output": 10_000}
        before_terra = datetime(2026, 7, 29, 12, tzinfo=timezone.utc)
        after_terra = datetime(2026, 7, 30, 12, tzinfo=timezone.utc)
        before_sol = datetime(2026, 8, 20, 12, tzinfo=timezone.utc)
        after_sol = datetime(2026, 8, 21, 12, tzinfo=timezone.utc)
        self.assertAlmostEqual(estimate_cost("gpt-5.6-terra", usage, before_terra), 0.31)
        self.assertAlmostEqual(estimate_cost("gpt-5.6-terra", usage, after_terra), 0.248)
        self.assertAlmostEqual(estimate_cost("gpt-5.6-sol", usage, before_sol), 0.62)
        self.assertAlmostEqual(estimate_cost("gpt-5.6-sol", usage, after_sol), 0.456)
        self.assertAlmostEqual(estimate_cost("gpt-5.6", usage, after_sol), 0.456)
        last_promo = datetime(2026, 11, 21, 23, 59, 59, tzinfo=timezone.utc)
        restored = datetime(2026, 11, 22, tzinfo=timezone.utc)
        self.assertAlmostEqual(estimate_cost("gpt-5.6-sol", usage, last_promo), 0.456)
        self.assertAlmostEqual(estimate_cost("gpt-5.6-sol", usage, restored), 0.62)
        self.assertAlmostEqual(estimate_cost("gpt-5.6", usage, restored), 0.62)
        before_astra = datetime(2026, 9, 2, 12, tzinfo=timezone.utc)
        after_astra = datetime(2026, 9, 3, 12, tzinfo=timezone.utc)
        self.assertIsNone(estimate_cost("gpt-6-astra", usage, before_astra))
        self.assertAlmostEqual(estimate_cost("gpt-6-astra", usage, after_astra), 1.14)
        before_gpt_6 = datetime(2026, 9, 21, 12, tzinfo=timezone.utc)
        after_gpt_6 = datetime(2026, 9, 22, 12, tzinfo=timezone.utc)
        self.assertIsNone(estimate_cost("gpt-6-sol", usage, before_gpt_6))
        self.assertIsNone(estimate_cost("gpt-6-luna", usage, before_gpt_6))
        self.assertAlmostEqual(estimate_cost("gpt-6-sol", usage, after_gpt_6), 0.228)
        self.assertAlmostEqual(estimate_cost("gpt-6-luna", usage, after_gpt_6), 0.0114)
        before_terra = datetime(2026, 10, 25, 12, tzinfo=timezone.utc)
        after_terra = datetime(2026, 10, 26, 12, tzinfo=timezone.utc)
        self.assertIsNone(estimate_cost("gpt-6.1-terra", usage, before_terra))
        self.assertAlmostEqual(estimate_cost("gpt-6.1-terra", usage, after_terra), 0.112)

    def test_latest_and_stats(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "2026/06/18/rollout-test.jsonl"
            path.parent.mkdir(parents=True)
            rows = [event("2026-06-18T09:00:00Z", "turn_context", {"model": "gpt-test"})]
            for minute, used, inputs, cached, outputs in ((1, 10, 100, 40, 20), (2, 11, 50, 10, 5)):
                rows.append(event(f"2026-06-18T09:0{minute}:00Z", "event_msg", {
                    "type": "token_count", "info": {"last_token_usage": {
                        "input_tokens": inputs, "cached_input_tokens": cached,
                        "output_tokens": outputs, "reasoning_output_tokens": 1}},
                    "rate_limits": {
                        "primary": {"used_percent": used, "window_minutes": 300, "resets_at": 9999999999},
                        "secondary": {"used_percent": 2, "window_minutes": 10080, "resets_at": 9999999999}}}))
            for stamp, inputs, cached, outputs in (
                    ("2026-05-18T09:00:00Z", 100, 40, 20),
                    ("2026-04-18T09:00:00Z", 200, 80, 40),
                    ("2026-03-18T09:00:00Z", 300, 120, 60)):
                rows.append(event(stamp, "event_msg", {"type": "token_count", "info": {
                    "last_token_usage": {"input_tokens": inputs, "cached_input_tokens": cached,
                    "output_tokens": outputs, "reasoning_output_tokens": 1}}}))
            path.write_text("".join(json.dumps(row) + "\n" for row in rows))
            self.assertEqual(latest_quota(root, now=0)["primary"]["used"], 11)
            stats = scan_stats(root, today=date(2026, 6, 18))
            self.assertEqual(stats["today"]["input"], 150)
            self.assertEqual(stats["today"]["cached"], 50)
            self.assertEqual(stats["today"]["output"], 25)
            self.assertEqual(stats["today"]["models"][0]["model"], "gpt-test")
            self.assertEqual(stats["today"]["unpriced_calls"], 2)
            self.assertEqual([stats[f"previous_{index}"]["input"] for index in range(1, 4)],
                             [100, 200, 300])
            self.assertEqual(stats["previous_names"],
                             {"previous_1": "Травень", "previous_2": "Квітень", "previous_3": "Березень"})

    def test_daily_history(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "2026/10/26/rollout-test.jsonl"
            path.parent.mkdir(parents=True)
            rows = [
                event("2026-10-26T10:00:00Z", "turn_context", {"model": "gpt-6.1-terra"}),
                event("2026-10-26T10:00:30Z", "response_item", {"type": "message", "role": "user"}),
                event("2026-10-26T10:00:35Z", "response_item", {"type": "message", "role": "user",
                      "internal_chat_message_metadata_passthrough": {
                          "content_item_kinds": ["additional_content.codex_apps_open_page"]}}),
                event("2026-10-26T10:00:40Z", "response_item", {"type": "message", "role": "user",
                      "internal_chat_message_metadata_passthrough": {"content_item_kinds": ["user.image"]}}),
                event("2026-10-26T10:00:45Z", "response_item", {"type": "message", "role": "assistant"}),
                event("2026-10-26T10:00:50Z", "response_item", {"type": "custom_tool_call"}),
                event("2026-10-26T10:00:55Z", "response_item", {"type": "message", "role": "developer"}),
                event("2026-10-26T10:01:00Z", "event_msg", {"type": "token_count", "info": {
                    "last_token_usage": {"input_tokens": 1000, "cached_input_tokens": 400,
                                         "output_tokens": 100, "reasoning_output_tokens": 20}}}),
                event("2026-10-27T10:00:00Z", "turn_context", {"model": "unknown-model"}),
                event("2026-10-27T10:00:30Z", "response_item", {"type": "message", "role": "user"}),
                event("2026-10-27T10:00:45Z", "response_item", {"type": "message", "role": "assistant"}),
                event("2026-10-27T10:01:00Z", "event_msg", {"type": "token_count", "info": {
                    "last_token_usage": {"input_tokens": 300, "cached_input_tokens": 50,
                                         "output_tokens": 20, "reasoning_output_tokens": 5}}}),
                event("2026-10-27T10:02:00Z", "turn_context", {"model": "empty-model"}),
                event("2026-10-27T10:03:00Z", "event_msg", {"type": "token_count", "info": {
                    "last_token_usage": {"input_tokens": 0, "cached_input_tokens": 0,
                                         "output_tokens": 0, "reasoning_output_tokens": 0}}}),
            ]
            path.write_text("".join(json.dumps(row) + "\n" for row in rows))
            history = scan_history(root, today=date(2026, 10, 27), days=3)

            self.assertEqual([row["date"] for row in history["days"]],
                             ["2026-10-25", "2026-10-26", "2026-10-27"])
            self.assertEqual(history["models"], ["gpt-6.1-terra", "unknown-model"])
            terra = history["days"][1]
            self.assertEqual((terra["input"], terra["cached"], terra["output"]), (1000, 400, 100))
            self.assertAlmostEqual(terra["cost"], 0.00112)
            self.assertEqual(history["days"][2]["unpriced_calls"], 1)
            self.assertEqual(sum(row["tokens"] for row in history["activity"]), 1420)
            self.assertEqual(sum(row["messages"] for row in history["activity"]), 3)
            self.assertEqual({row["model"] for row in history["activity"]},
                             {"gpt-6.1-terra", "unknown-model"})
            terra_activity = next(row for row in history["activity"] if row["model"] == "gpt-6.1-terra")
            self.assertEqual(terra_activity["messages"], 2)
            local_stamp = datetime.fromisoformat("2026-10-26T10:01:00+00:00").astimezone()
            self.assertEqual((terra_activity["date"], terra_activity["weekday"], terra_activity["hour"]),
                             (local_stamp.date().isoformat(), local_stamp.weekday(), local_stamp.hour))

    def test_codex_auto_review_is_excluded_from_stats_and_history(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "2026/11/02/rollout-review.jsonl"
            path.parent.mkdir(parents=True)
            rows = [
                event("2026-11-02T10:00:00Z", "turn_context", {"model": "gpt-6.1-terra"}),
                event("2026-11-02T10:01:00Z", "event_msg", {"type": "token_count", "info": {
                    "last_token_usage": {"input_tokens": 100, "cached_input_tokens": 40,
                                         "output_tokens": 10, "reasoning_output_tokens": 3}}}),
                event("2026-11-02T10:02:00Z", "turn_context", {"model": "codex-auto-review"}),
                event("2026-11-02T10:02:30Z", "response_item", {"type": "message", "role": "user"}),
                event("2026-11-02T10:02:45Z", "response_item", {"type": "message", "role": "assistant"}),
                event("2026-11-02T10:03:00Z", "event_msg", {"type": "token_count", "info": {
                    "last_token_usage": {"input_tokens": 5000, "cached_input_tokens": 4500,
                                         "output_tokens": 100, "reasoning_output_tokens": 20}}}),
                event("2026-11-02T10:04:00Z", "turn_context", {"model": "gpt-6.1-terra"}),
                event("2026-11-02T10:04:30Z", "response_item", {"type": "message", "role": "user"}),
                event("2026-11-02T10:04:45Z", "response_item", {"type": "message", "role": "assistant"}),
                event("2026-11-02T10:05:00Z", "event_msg", {"type": "token_count", "info": {
                    "last_token_usage": {"input_tokens": 50, "cached_input_tokens": 10,
                                         "output_tokens": 5, "reasoning_output_tokens": 2}}}),
            ]
            path.write_text("".join(json.dumps(row) + "\n" for row in rows))

            stats = scan_stats(root, today=date(2026, 11, 2))
            history = scan_history(root, today=date(2026, 11, 2), days=1)

            self.assertEqual(stats["today"]["input"], 150)
            self.assertEqual([row["model"] for row in stats["today"]["models"]], ["gpt-6.1-terra"])
            self.assertEqual(history["models"], ["gpt-6.1-terra"])
            self.assertEqual(history["days"][0]["input"], 150)
            self.assertEqual(sum(row["tokens"] for row in history["activity"]), 165)
            self.assertEqual(sum(row["messages"] for row in history["activity"]), 1)
            self.assertEqual({row["model"] for row in history["activity"]}, {"gpt-6.1-terra"})

    def test_latest_quota_selects_newest_snapshot_across_multiple_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            file_older_snap = root / "session_a" / "rollout-a.jsonl"
            file_newer_snap = root / "session_b" / "rollout-b.jsonl"
            file_older_snap.parent.mkdir(parents=True)
            file_newer_snap.parent.mkdir(parents=True)

            row_older = event("2026-11-08T10:00:00Z", "event_msg", {
                "type": "token_count",
                "rate_limits": {
                    "primary": {"used_percent": 30, "window_minutes": 300, "resets_at": 9999999999},
                    "secondary": None,
                },
            })
            row_newer = event("2026-11-08T12:00:00Z", "event_msg", {
                "type": "token_count",
                "rate_limits": {
                    "primary": {"used_percent": 75, "window_minutes": 300, "resets_at": 9999999999},
                    "secondary": None,
                },
            })

            file_newer_snap.write_text(json.dumps(row_newer) + "\n")
            # Write file_older_snap second so its filesystem mtime is newer or equal
            file_older_snap.write_text(json.dumps(row_older) + "\n")

            quota = latest_quota(root, now=0)
            self.assertIsNotNone(quota)
            self.assertEqual(quota["primary"]["used"], 75)
            self.assertEqual(quota["snapshot"], datetime(2026, 11, 8, 12, 0, tzinfo=timezone.utc))

    def test_scan_stats_handles_unpriced_and_priced_models_together(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "2026/11/08/rollout-mix.jsonl"
            path.parent.mkdir(parents=True)
            rows = [
                event("2026-11-08T10:00:00Z", "turn_context", {"model": "gpt-6.1-terra"}),
                event("2026-11-08T10:01:00Z", "event_msg", {"type": "token_count", "info": {
                    "last_token_usage": {"input_tokens": 1000, "cached_input_tokens": 200,
                                         "output_tokens": 100, "reasoning_output_tokens": 10}}}),
                event("2026-11-08T10:02:00Z", "turn_context", {"model": "unpriced-future-model"}),
                event("2026-11-08T10:03:00Z", "event_msg", {"type": "token_count", "info": {
                    "last_token_usage": {"input_tokens": 500, "cached_input_tokens": 100,
                                         "output_tokens": 50, "reasoning_output_tokens": 5}}}),
            ]
            path.write_text("".join(json.dumps(r) + "\n" for r in rows))

            stats = scan_stats(root, today=date(2026, 11, 8))["today"]
            self.assertEqual(stats["input"], 1500)
            self.assertEqual(stats["output"], 150)
            self.assertEqual(stats["unpriced_calls"], 1)
            # Cost should come only from gpt-6.1-terra:
            # (800 * 1.0 + 200 * 0.05 + 100 * 5.0) / 1_000_000 = (800 + 10 + 500)/1M = 0.00131
            self.assertAlmostEqual(stats["cost"], 0.00131)
            models = {m["model"]: m for m in stats["models"]}
            self.assertEqual(models["unpriced_calls" if "unpriced_calls" in models else "unpriced-future-model"]["unpriced_calls"], 1)
            self.assertEqual(models["gpt-6.1-terra"]["unpriced_calls"], 0)


if __name__ == "__main__":
    unittest.main()
