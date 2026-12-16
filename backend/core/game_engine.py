"""Reusable server-side scoring rules for benchmark-style games."""
from __future__ import annotations

import math
import random
import re
from typing import Any

GAME_TYPES = {
    "reaction": {"label": "Reaction", "unit": "ms"},
    "sequence": {"label": "Sequence Memory", "unit": "level"},
    "number_memory": {"label": "Number Memory", "unit": "digits"},
    "visual_memory": {"label": "Visual Memory", "unit": "squares"},
    "typing": {"label": "Typing", "unit": "WPM"},
}

DEFAULT_RANGES = [
    {"min": 80, "max": 100, "xp": 100},
    {"min": 60, "max": 79, "xp": 75},
    {"min": 40, "max": 59, "xp": 50},
    {"min": 20, "max": 39, "xp": 25},
    {"min": 0, "max": 19, "xp": 10},
]

TYPING_TEXT = (
    "Small steps can build strong habits. Keep learning, stay curious, "
    "and choose actions that move you towards the future you want."
)


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def normalise_reaction(milliseconds: float) -> float:
    # Reaction scoring is deliberately stricter and easier to understand:
    # 250 ms represents a top-tier result and 550 ms the lower scoring floor.
    # Faster client values are capped so timing tricks cannot exceed 100%.
    return clamp((550.0 - milliseconds) / 300.0 * 100.0, 0.0, 100.0)


def normalise_linear(value: float, low: float, high: float) -> float:
    if high <= low:
        return 0.0
    return clamp((value - low) / (high - low) * 100.0, 0.0, 100.0)


def ranges_are_valid(ranges: Any) -> bool:
    if not isinstance(ranges, list) or not ranges:
        return False
    try:
        clean = sorted(
            [{"min": int(x["min"]), "max": int(x["max"]), "xp": int(x["xp"])} for x in ranges],
            key=lambda x: x["min"], reverse=True,
        )
    except (KeyError, TypeError, ValueError):
        return False
    if clean[0]["max"] != 100 or clean[-1]["min"] != 0:
        return False
    return all(
        0 <= x["min"] <= x["max"] <= 100 and x["xp"] >= 0
        and (i == len(clean) - 1 or x["min"] == clean[i + 1]["max"] + 1)
        for i, x in enumerate(clean)
    )




def validate_game_scoring(game_type: str, rules: Any) -> tuple[list[dict[str, Any]] | None, str | None]:
    """Validate and normalize benchmark scoring rules before persistence.

    Thresholds are unique and bounded; rule count is deliberately capped so
    scoring remains deterministic and inexpensive at submission time.
    """
    if game_type not in GAME_TYPES:
        return None, "Unsupported game type for scoring rules"
    if not isinstance(rules, list) or not 1 <= len(rules) <= 20:
        return None, "Provide between 1 and 20 scoring rules"
    threshold_key = "maxMs" if game_type == "reaction" else "minWpm" if game_type == "typing" else "min"
    limits = {"maxMs": (80.0, 5000.0), "minWpm": (0.0, 200.0), "min": (1.0, 1000.0)}
    clean = []
    seen = set()
    for row in rules:
        if not isinstance(row, dict):
            return None, "Invalid game scoring rule"
        raw_threshold = row.get(threshold_key)
        raw_xp = row.get("xp")
        if isinstance(raw_threshold, bool) or isinstance(raw_xp, bool):
            return None, f"Invalid {game_type} scoring rule"
        try:
            threshold = float(raw_threshold)
            xp_number = float(raw_xp)
            xp = int(xp_number)
        except (TypeError, ValueError, OverflowError):
            return None, f"Invalid {game_type} scoring rule"
        low, high = limits[threshold_key]
        if (not math.isfinite(threshold) or not low <= threshold <= high
                or not math.isfinite(xp_number) or not xp_number.is_integer()
                or (threshold_key == 'min' and not threshold.is_integer())
                or xp < 0 or xp > 5000):
            return None, f"Invalid {game_type} scoring rule"
        if threshold in seen:
            return None, f"Duplicate {threshold_key} scoring threshold"
        seen.add(threshold)
        clean.append({threshold_key: threshold, "xp": xp})
    clean.sort(key=lambda item: item[threshold_key], reverse=(threshold_key != "maxMs"))
    return clean, None


def validate_drawing_ranges(ranges: Any) -> tuple[list[dict[str, int]] | None, str | None]:
    if not isinstance(ranges, list) or not 1 <= len(ranges) <= 10:
        return None, "Provide between 1 and 10 drawing scoring ranges"
    clean = []
    for row in ranges:
        if not isinstance(row, dict):
            return None, "Invalid drawing scoring range"
        try:
            if any(isinstance(row.get(key), bool) for key in ('min','max','xp')):
                return None, "Invalid drawing scoring range"
            raw_min, raw_max, raw_xp = float(row['min']), float(row['max']), float(row['xp'])
        except (KeyError, TypeError, ValueError, OverflowError):
            return None, "Invalid drawing scoring range"
        if (not all(math.isfinite(v) and v.is_integer() for v in (raw_min, raw_max, raw_xp))
                or not 0 <= raw_min <= raw_max <= 100 or not 0 <= raw_xp <= 5000):
            return None, "Invalid drawing scoring range"
        clean.append({'min': int(raw_min), 'max': int(raw_max), 'xp': int(raw_xp)})
    if not ranges_are_valid(clean):
        return None, "Drawing scoring ranges must cover 0–100% continuously without gaps or overlaps"
    return sorted(clean, key=lambda row: row['min'], reverse=True), None


def xp_for_performance(performance: float, ranges: Any, default_xp: int) -> int:
    value = int(round(clamp(performance, 0, 100)))
    clean = ranges if ranges_are_valid(ranges) else DEFAULT_RANGES
    for row in sorted(clean, key=lambda x: int(x["min"]), reverse=True):
        if int(row["min"]) <= value <= int(row["max"]):
            return max(0, min(5000, int(row["xp"])))
    return max(0, min(5000, int(default_xp)))



def default_game_scoring(game_type: str, game_config: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    cfg = game_config if isinstance(game_config, dict) else {}
    difficulty = max(1, int(cfg.get("difficulty", 6) or 6))
    digits = int(cfg.get("digits", 7) or 7)
    if game_type == "reaction":
        return [{"maxMs": 250, "xp": 100}, {"maxMs": 300, "xp": 80}, {"maxMs": 350, "xp": 60}, {"maxMs": 400, "xp": 45}, {"maxMs": 450, "xp": 30}, {"maxMs": 5000, "xp": 15}]
    if game_type == "sequence":
        return [{"min": difficulty, "xp": 100}, {"min": max(6, difficulty - 2), "xp": 80}, {"min": max(6, difficulty - 4), "xp": 60}, {"min": 6, "xp": 30}]
    if game_type == "number_memory":
        return [{"min": digits, "xp": 100}, {"min": max(4, digits - 1), "xp": 80}, {"min": max(4, digits - 2), "xp": 55}, {"min": 4, "xp": 25}]
    if game_type == "visual_memory":
        size = int(cfg.get("gridSize", 4) or 4)
        count = int(cfg.get("targetCount", max(3, size)) or max(3, size))
        return [{"min": count, "xp": 100}, {"min": max(2, count - 1), "xp": 70}, {"min": 2, "xp": 35}]
    if game_type == "typing":
        return [{"minWpm": 80, "xp": 100}, {"minWpm": 65, "xp": 80}, {"minWpm": 50, "xp": 60}, {"minWpm": 35, "xp": 40}, {"minWpm": 20, "xp": 20}]
    return DEFAULT_RANGES.copy()

def attempt_selection_metric(game_type: str, raw_score: float, performance: float) -> float:
    """Metric used to choose the winning attempt for a benchmark game.

    Typing XP thresholds are expressed in WPM, so best-attempt selection must
    compare WPM rather than the accuracy-adjusted display performance. Other
    benchmark games use normalized performance (higher is better).
    """
    if game_type == "typing":
        return float(raw_score or 0)
    return float(performance or 0)


def game_specific_xp(game_type: str, raw_score: float, game_config: dict[str, Any] | None, fallback_ranges: Any, default_xp: int) -> int:
    cfg = game_config if isinstance(game_config, dict) else {}
    if "scoring" in cfg:
        scoring = cfg.get("scoring")
        clean, error = validate_game_scoring(game_type, scoring)
        # Fail closed for persisted malformed custom rules. Never silently drop
        # bad rows or substitute a different scoring schedule at award time.
        if error:
            return 0
    else:
        clean = default_game_scoring(game_type, cfg)
    if game_type == "reaction":
        for row in sorted(clean, key=lambda x: float(x.get("maxMs", 999999))):
            if raw_score <= float(row.get("maxMs", 999999)):
                return max(0, min(5000, int(row.get("xp", 0))))
    elif game_type in {"sequence", "number_memory", "visual_memory"}:
        for row in sorted(clean, key=lambda x: int(x.get("min", 0)), reverse=True):
            if raw_score >= int(row.get("min", 0)):
                return max(0, min(5000, int(row.get("xp", 0))))
    elif game_type == "typing":
        for row in sorted(clean, key=lambda x: float(x.get("minWpm", 0)), reverse=True):
            if raw_score >= float(row.get("minWpm", 0)):
                return max(0, min(5000, int(row.get("xp", 0))))
    return 0

def make_challenge(game_type: str, config: dict[str, Any] | None = None) -> dict[str, Any]:
    config = config if isinstance(config, dict) else {}
    if game_type == "reaction":
        return {"gameType": game_type, "minDelayMs": 900, "maxDelayMs": 2200}
    if game_type == "sequence":
        level = max(1, min(16, int(config.get("difficulty", 6) or 6)))
        rng = random.SystemRandom()
        # Sequence memory uses a 4x4 board. Every displayed position is unique
        # within a round so the player never sees the same tile flash twice.
        sequence = rng.sample(range(16), level)
        return {"gameType": game_type, "sequence": sequence, "gridSize": 4, "visibleCount": 0}
    if game_type == "number_memory":
        digits = int(clamp(int(config.get("digits", 7)), 4, 12))
        number = "".join(str(random.SystemRandom().randrange(10)) for _ in range(digits))
        return {"gameType": game_type, "number": number}
    if game_type == "visual_memory":
        size = int(clamp(int(config.get("gridSize", 4)), 3, 6))
        count = int(clamp(int(config.get("targetCount", max(3, size))), 2, size * size - 1))
        cells = list(range(size * size))
        random.SystemRandom().shuffle(cells)
        return {"gameType": game_type, "gridSize": size, "targets": sorted(cells[:count])}
    if game_type == "typing":
        return {"gameType": game_type, "text": str(config.get("text") or TYPING_TEXT)[:500]}
    raise ValueError("Unsupported game type")


def score_attempt(game_type: str, challenge: dict[str, Any], result: dict[str, Any]) -> tuple[float, str, float]:
    """Return raw score, unit, and 0..100 performance. Raises ValueError on invalid results."""
    if game_type == "reaction":
        ms = float(result.get("milliseconds"))
        if not 80 <= ms <= 5000:
            raise ValueError("Reaction time is outside the valid range")
        return ms, "ms", normalise_reaction(ms)

    if game_type == "sequence":
        expected = challenge.get("sequence")
        answer = result.get("sequence")
        if not isinstance(expected, list) or not isinstance(answer, list):
            raise ValueError("Invalid sequence result")
        grid_size = int(challenge.get("gridSize", 4) or 4)
        cell_count = max(1, grid_size * grid_size)
        if len(answer) > len(expected) or len(set(int(a) for a in answer)) != len(answer) or any(int(a) not in range(cell_count) for a in answer):
            raise ValueError("Invalid sequence result")
        correct = sum(1 for answer_tile, expected_tile in zip(answer, expected)
                      if int(answer_tile) == int(expected_tile))
        return float(correct), "level", normalise_linear(correct, 0, max(1, len(expected)))

    if game_type == "number_memory":
        expected = str(challenge.get("number", ""))
        answer = re.sub(r"\D", "", str(result.get("number", "")))
        if not expected or len(answer) > 20:
            raise ValueError("Invalid number result")
        # Compare digit positions independently instead of stopping at the
        # first typo, so later correctly recalled digits retain their credit.
        correct_digits = sum(1 for index, digit in enumerate(answer[:len(expected)])
                             if digit == expected[index])
        return float(correct_digits), "digits", normalise_linear(correct_digits, 4, 12)

    if game_type == "visual_memory":
        targets = {int(x) for x in challenge.get("targets", [])}
        selected_raw = result.get("selected")
        if not isinstance(selected_raw, list):
            raise ValueError("Invalid visual memory result")
        try:
            selected = {int(x) for x in selected_raw}
        except (TypeError, ValueError):
            raise ValueError("Invalid visual memory result")
        size = int(challenge.get("gridSize", 4))
        if any(x < 0 or x >= size * size for x in selected):
            raise ValueError("Invalid visual memory result")
        correct = len(selected & targets)
        mistakes = len(selected - targets)
        if correct + mistakes > size * size:
            raise ValueError("Invalid visual memory result")
        net_correct = max(0, correct - mistakes)
        performance = normalise_linear(net_correct, 0, max(1, len(targets)))
        return float(net_correct), "squares", performance

    if game_type == "typing":
        text = str(challenge.get("text", ""))
        typed = str(result.get("text", ""))[: max(0, len(text) + 50)]
        duration_ms = float(result.get("durationMs"))
        if not 1500 <= duration_ms <= 300000:
            raise ValueError("Typing duration is outside the valid range")
        chars = min(len(typed), len(text))
        correct = sum(1 for i in range(chars) if typed[i] == text[i])
        accuracy = correct / max(1, len(text))
        wpm = (correct / 5.0) / (duration_ms / 60000.0)
        wpm = clamp(wpm, 0, 200)
        performance = clamp(normalise_linear(wpm, 20, 80) * (0.65 + 0.35 * accuracy), 0, 100)
        return round(wpm, 2), "WPM", performance

    raise ValueError("Unsupported game type")
