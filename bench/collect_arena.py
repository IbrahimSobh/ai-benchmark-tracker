"""Arena (arena.ai). Method: Arena's official Hugging Face dataset (CC-BY-4.0).

arena.ai pages sit behind a Cloudflare bot check, so this collector does NOT scrape them.
Dataset: https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset
"""
from __future__ import annotations

import io

import pandas as pd

from .common import CROWD, Row, board_failed, fetch_bytes, require_rows, save_raw
from .names import canonicalize

HF = "https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset/resolve/main/{cfg}/latest-00000-of-00001.parquet"

# The dataset's Agent Arena "score" is a raw value (about -0.2 to 0.35). The arena.ai page we link to
# shows the "Agent Arena Index" instead, which is INDEX_BASE + INDEX_SCALE x score: checked on
# 2026-12-16 against the page's top 14 models, all within 1 point. Arena does not publish this
# formula, so tracker.py checks the leader's index against INDEX_RANGE and alerts if it drifts.
INDEX_BASE, INDEX_SCALE = 1100.0, 1000.0
INDEX_RANGE = (900.0, 1800.0)


def to_index(score: float) -> float:
    """Raw Agent Arena score -> the Agent Arena Index shown on arena.ai."""
    return INDEX_BASE + INDEX_SCALE * score


BOARDS = [
    # dataset config, benchmark name, page url, score col, low col, high col, unit, convert
    ("agent", "Agent Arena", "https://arena.ai/leaderboard/agent",
     "score", "score_ci_lower", "score_ci_upper", "Index", to_index),
    # WebDev's "rating" is already the number arena.ai shows (checked 2026-12-16).
    ("webdev", "WebDev Arena", "https://arena.ai/leaderboard/code/webdev",
     "rating", "rating_lower", "rating_upper", "Elo", float),
]


def collect(day: str, alerts: list | None = None) -> list[Row]:
    rows: list[Row] = []
    for board in BOARDS:
        try:
            rows += _board(day, *board)
        except Exception as e:  # one broken board must not hide the other
            board_failed(alerts, "Arena", board[1], f"Arena dataset {board[0]}", e)
    return rows


def _board(day: str, cfg: str, bench: str, page: str, sc: str, lo: str, hi: str, unit: str,
           conv) -> list[Row]:
    raw = fetch_bytes(HF.format(cfg=cfg))
    save_raw(day, f"arena_{cfg}.parquet", raw)
    df = pd.read_parquet(io.BytesIO(raw))
    df = df[df["category"] == "overall"]
    board = []
    for _, r in df.iterrows():
        model, setup = canonicalize(r["model_name"])
        cost = r.get("cost_per_task_p50")
        board.append(Row(
            benchmark=bench, version="", model=model, model_raw=r["model_name"], setup=setup,
            score=round(conv(float(r[sc])), 1), unit=unit,
            margin_low=round(conv(float(r[lo])), 1),
            margin_high=round(conv(float(r[hi])), 1),
            cost=None if cost is None or pd.isna(cost) else round(float(cost), 2),
            cost_basis="USD per task (median)" if cost is not None and not pd.isna(cost) else "",
            rank=int(r["rank"]), source_url=page, trust=CROWD,
            source_date=str(r["leaderboard_publish_date"]), collected=day,
            note=("Arena's Hugging Face leaderboard dataset, CC-BY-4.0"
                  + (f"; Index = {INDEX_BASE:g} + {INDEX_SCALE:g} x dataset score" if unit == "Index" else "")),
        ))
    return require_rows(board, f"Arena {cfg}")
