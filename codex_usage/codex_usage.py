#!/usr/bin/env python3
"""Parse quota and token counters from local Codex rollout logs."""

import json
import os
import subprocess
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

CODEX_HOME = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
SESSIONS_DIR = CODEX_HOME / "sessions"

# Standard-tier API-equivalent USD prices per 1M text tokens.
PRICE_HISTORY = {
    "gpt-6.3-astra": [
        (date(2026, 12, 11), {"input": 8.00, "cached": 0.40, "output": 40.00, "long": True}),
    ],
    "gpt-6.2-sol": [
        (date(2026, 11, 17), {"input": 2.00, "cached": 0.10, "output": 10.00, "long": True}),
    ],
    "gpt-6.2-astra": [
        (date(2026, 11, 17), {"input": 8.00, "cached": 0.40, "output": 40.00, "long": True}),
    ],
    "gpt-6-astra": [
        (date(2026, 9, 3), {"input": 10.00, "cached": 1.00, "output": 50.00, "long": True}),
    ],
    "gpt-6-sol": [
        (date(2026, 9, 22), {"input": 2.00, "cached": 0.20, "output": 10.00, "long": True}),
    ],
    "gpt-6.1-sol": [
        (date(2026, 9, 29), {"input": 2.00, "cached": 0.10, "output": 10.00, "long": True}),
    ],
    "gpt-6.1-terra": [
        (date(2026, 10, 26), {"input": 1.00, "cached": 0.05, "output": 5.00, "long": True}),
    ],
    "gpt-6-luna": [
        (date(2026, 9, 22), {"input": 0.10, "cached": 0.01, "output": 0.50, "long": True}),
    ],
    "gpt-5.6-sol": [
        (date(2026, 7, 9), {"input": 5.00, "cached": 0.50, "output": 30.00, "long": True}),
        (date(2026, 8, 21), {"input": 4.00, "cached": 0.40, "output": 20.00, "long": True}),
        # Estimated cutoff: promotional pricing was guaranteed through at least Nov 21.
        (date(2026, 11, 22), {"input": 5.00, "cached": 0.50, "output": 30.00, "long": True}),
    ],
    "gpt-5.6-terra": [
        (date(2026, 7, 9), {"input": 2.50, "cached": 0.25, "output": 15.00, "long": True}),
        (date(2026, 7, 30), {"input": 2.00, "cached": 0.20, "output": 12.00, "long": True}),
    ],
    "gpt-5.6-luna": [
        (date(2026, 7, 9), {"input": 1.00, "cached": 0.10, "output": 6.00, "long": True}),
        (date(2026, 7, 30), {"input": 0.20, "cached": 0.02, "output": 1.20, "long": True}),
    ],
    "gpt-5.5": [(date.min, {"input": 5.00, "cached": 0.50, "output": 30.00, "long": True})],
    "gpt-5.4-mini": [(date.min, {"input": 0.75, "cached": 0.075, "output": 4.50, "long": False})],
    "gpt-5.4": [(date.min, {"input": 2.50, "cached": 0.25, "output": 15.00, "long": True})],
}
MODEL_ALIASES = {"gpt-5.6": "gpt-5.6-sol"}
EXCLUDED_MODELS = {"codex-auto-review"}


def _number(value):
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _timestamp(value):
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None


def _duration(seconds):
    minutes = max(0, seconds) // 60
    days, minutes = divmod(minutes, 1440)
    hours, minutes = divmod(minutes, 60)
    if days:
        return f"{days}д {hours}г"
    if hours:
        return f"{hours}г {minutes:02d}хв"
    return f"{minutes}хв"


def _window(data, now):
    data = data or {}
    minutes = _number(data.get("window_minutes"))
    resets_at = _number(data.get("resets_at"))
    seconds = max(0, resets_at - int(now)) if resets_at else 0
    return {
        "used": min(100, _number(data.get("used_percent"))),
        "remaining": min(100, int(seconds * 100 / (minutes * 60))) if minutes else 0,
        "resets_at": resets_at or None,
        "reset": _duration(seconds) if resets_at else None,
        "minutes": minutes,
    }


def parse_quota(record, now=None):
    payload = record.get("payload", {})
    limits = payload.get("rate_limits")
    if (record.get("type"), payload.get("type")) != ("event_msg", "token_count"):
        return None
    if not isinstance(limits, dict) or not limits.get("primary"):
        return None
    now = now if now is not None else datetime.now(timezone.utc).timestamp()
    return {
        "primary": _window(limits.get("primary"), now),
        "secondary": _window(limits.get("secondary"), now),
        "plan": limits.get("plan_type"),
        "credits": limits.get("credits"),
        "snapshot": _timestamp(record.get("timestamp")),
    }


def _files(root):
    roots = [root]
    if root == SESSIONS_DIR:
        roots.append(root.parent / "archived_sessions")
    paths = []
    for directory in roots:
        if directory.exists():
            paths.extend(directory.glob("**/rollout-*.jsonl"))
            paths.extend(directory.glob("**/rollout-*.jsonl.zst"))
    return sorted(paths, key=lambda path: path.stat().st_mtime, reverse=True)


def _records(path, include_messages=False):
    process = None
    try:
        if path.suffix == ".zst":
            process = subprocess.Popen(
                ["zstd", "-dc", str(path)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding="utf-8", errors="replace")
            source = process.stdout
        else:
            source = path.open(encoding="utf-8", errors="replace")
        with source:
            for line in source:
                if ('"token_count"' not in line and '"turn_context"' not in line
                        and not (include_messages and '"response_item"' in line and '"message"' in line)):
                    continue
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    continue
        if process is not None:
            process.wait()
    except OSError:
        return
    finally:
        if process is not None and process.poll() is None:
            process.kill()
            process.wait()


def latest_quota(root=SESSIONS_DIR, now=None):
    best = None
    for path in _files(root):
        for record in _records(path):
            quota = parse_quota(record, now)
            if quota and (not best or (
                quota["snapshot"] and (not best["snapshot"] or quota["snapshot"] > best["snapshot"])
            )):
                best = quota
    return best


def _usage(data):
    inputs = _number(data.get("input_tokens"))
    return {
        "input": inputs,
        "cached": min(inputs, _number(data.get("cached_input_tokens"))),
        "output": _number(data.get("output_tokens")),
        "reasoning": _number(data.get("reasoning_output_tokens")),
    }


def _price(model, stamp=None):
    model = MODEL_ALIASES.get(model, model)
    name = next((name for name in sorted(PRICE_HISTORY, key=len, reverse=True)
                 if model == name or model.startswith(name + "-")), None)
    if not name:
        return None
    day = stamp.astimezone(timezone.utc).date() if stamp and stamp.tzinfo else (
        stamp.date() if stamp else date.max)
    return next((price for starts, price in reversed(PRICE_HISTORY[name]) if day >= starts), None)


def estimate_cost(model, usage, stamp=None):
    """Return an API-equivalent USD estimate, or None for an unknown model."""
    price = _price(model, stamp)
    if not price:
        return None
    inputs = usage["input"]
    cached = min(inputs, usage["cached"])
    input_multiplier = 2 if price["long"] and inputs > 272_000 else 1
    output_multiplier = 1.5 if price["long"] and inputs > 272_000 else 1
    return ((inputs - cached) * price["input"] * input_multiplier
            + cached * price["cached"] * input_multiplier
            + usage["output"] * price["output"] * output_multiplier) / 1_000_000


def scan_stats(root=SESSIONS_DIR, today=None):
    if not root.exists():
        return None
    today = today or date.today()
    month = today.replace(day=1)
    periods = {"today": (today, today), "week": (today - timedelta(days=6), today),
               "month": (month, today)}
    cursor = month
    for index in range(1, 4):
        end = cursor - timedelta(days=1)
        start = end.replace(day=1)
        periods[f"previous_{index}"] = (start, end)
        cursor = start
    totals = {key: defaultdict(lambda: defaultdict(int)) for key in periods}
    daily = defaultdict(int)

    for path in reversed(_files(root)):
        model, prior = "unknown", None
        for record in _records(path):
            payload = record.get("payload", {})
            if record.get("type") == "turn_context":
                model = payload.get("model") or model
                continue
            if (record.get("type"), payload.get("type")) != ("event_msg", "token_count"):
                continue
            info = payload.get("info") or {}
            current = info.get("total_token_usage")
            last = info.get("last_token_usage")
            if isinstance(current, dict) and isinstance(prior, dict) and _usage(current) == _usage(prior):
                values = None
            elif isinstance(last, dict):
                values = _usage(last)
            elif isinstance(current, dict) and isinstance(prior, dict):
                current_values, prior_values = _usage(current), _usage(prior)
                values = {key: max(0, current_values[key] - prior_values[key]) for key in current_values}
            else:
                values = None
            if isinstance(current, dict):
                prior = current
            if model in EXCLUDED_MODELS:
                continue
            stamp = _timestamp(record.get("timestamp"))
            if not values or not stamp:
                continue
            day = stamp.astimezone().date()
            if not cursor <= day <= today:
                continue
            daily[day] += values["input"] + values["output"]
            cost = estimate_cost(model, values, stamp)
            for period, (start, end) in periods.items():
                if not start <= day <= end:
                    continue
                for name, value in values.items():
                    totals[period][model][name] += value
                if cost is None:
                    totals[period][model]["unpriced_calls"] += 1
                else:
                    totals[period][model]["cost"] += cost

    result = {}
    for period, models in totals.items():
        summary = defaultdict(int)
        rows = []
        for model, values in models.items():
            rows.append({"model": model, "unpriced_calls": 0, **values})
            for name, value in values.items():
                summary[name] += value
        rows.sort(key=lambda row: row["input"] + row["output"], reverse=True)
        result[period] = {"unpriced_calls": 0, **summary, "models": rows}
    month_names = ["Січень", "Лютий", "Березень", "Квітень", "Травень", "Червень",
        "Липень", "Серпень", "Вересень", "Жовтень", "Листопад", "Грудень"]
    result["previous_names"] = {
        key: month_names[start.month - 1]
        for key, (start, _) in periods.items() if key.startswith("previous_")
    }
    result["spark"] = [daily[today - timedelta(days=i)] for i in range(6, -1, -1)]
    return result


def scan_history(root=SESSIONS_DIR, today=None, days=90):
    if not root.exists():
        return None
    today = today or date.today()
    start = today - timedelta(days=days - 1)
    daily = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))
    activity = defaultdict(lambda: {"tokens": 0, "messages": 0})

    for path in reversed(_files(root)):
        model, prior = "unknown", None
        for record in _records(path, include_messages=True):
            payload = record.get("payload", {})
            if record.get("type") == "turn_context":
                model = payload.get("model") or model
                continue
            if record.get("type") == "response_item":
                if payload.get("type") != "message" or payload.get("role") != "user":
                    continue
                metadata = payload.get("internal_chat_message_metadata_passthrough")
                content_kinds = metadata.get("content_item_kinds") if isinstance(metadata, dict) else None
                if (content_kinds and not any(
                        isinstance(kind, str) and kind.startswith("user.") for kind in content_kinds)):
                    continue
                if model in EXCLUDED_MODELS:
                    continue
                stamp = _timestamp(record.get("timestamp"))
                if not stamp:
                    continue
                local_stamp = stamp.astimezone()
                day = local_stamp.date()
                if start <= day <= today:
                    activity[(day, local_stamp.hour, model)]["messages"] += 1
                continue
            if (record.get("type"), payload.get("type")) != ("event_msg", "token_count"):
                continue
            info = payload.get("info") or {}
            current = info.get("total_token_usage")
            last = info.get("last_token_usage")
            if isinstance(current, dict) and isinstance(prior, dict) and _usage(current) == _usage(prior):
                values = None
            elif isinstance(last, dict):
                values = _usage(last)
            elif isinstance(current, dict) and isinstance(prior, dict):
                current_values, prior_values = _usage(current), _usage(prior)
                values = {key: max(0, current_values[key] - prior_values[key]) for key in current_values}
            else:
                values = None
            if isinstance(current, dict):
                prior = current
            if model in EXCLUDED_MODELS:
                continue
            stamp = _timestamp(record.get("timestamp"))
            if not values or not stamp or not any(values.values()):
                continue
            local_stamp = stamp.astimezone()
            day = local_stamp.date()
            if not start <= day <= today:
                continue
            row = daily[day][model]
            for name, value in values.items():
                row[name] += value
            activity[(day, local_stamp.hour, model)]["tokens"] += values["input"] + values["output"]
            cost = estimate_cost(model, values, stamp)
            if cost is None:
                row["unpriced_calls"] += 1
            else:
                row["cost"] += cost

    dates = [start + timedelta(days=offset) for offset in range(days)]
    series, all_models = [], set()
    for day in dates:
        models = []
        for model, values in daily[day].items():
            all_models.add(model)
            models.append({
                "model": model,
                "input": int(values["input"]),
                "cached": int(values["cached"]),
                "output": int(values["output"]),
                "reasoning": int(values["reasoning"]),
                "cost": values["cost"],
                "unpriced_calls": int(values["unpriced_calls"]),
            })
        models.sort(key=lambda row: row["input"] + row["output"], reverse=True)
        series.append({
            "date": day.isoformat(),
            "input": sum(row["input"] for row in models),
            "cached": sum(row["cached"] for row in models),
            "output": sum(row["output"] for row in models),
            "reasoning": sum(row["reasoning"] for row in models),
            "cost": sum(row["cost"] for row in models),
            "unpriced_calls": sum(row["unpriced_calls"] for row in models),
            "models": models,
        })
    return {"start": start.isoformat(), "end": today.isoformat(),
            "models": sorted(all_models), "days": series,
            "activity": [{"date": day.isoformat(), "weekday": day.weekday(), "hour": hour,
                          "model": model, "tokens": value["tokens"], "messages": value["messages"]}
                         for (day, hour, model), value in sorted(activity.items())]}
