"""Headline sentiment from FinBERT, a language model for financial text. Runs on this computer."""

from __future__ import annotations

import hashlib
import os
import sys
from collections.abc import Callable
from pathlib import Path

from luck_or_skill.data.cache import Database

MODEL = "ProsusAI/finbert"
REVISION = "0bc2ac10dda6929bcb1f77ccc43c7ec5c424f031"  # pinned, so scores can't shift silently
BATCH = 32


class SentimentUnavailable(Exception):
    """The model couldn't be loaded, so the News factor is missing."""


class FinBert:
    """Scores are saved, so the slow model only loads when there are new headlines."""

    def __init__(
        self,
        database: Database,
        folder: Path,
        model: Callable[[list[str]], list[float]] | None = None,
    ):
        self._database = database
        self._folder = folder
        self._model = model

    def __call__(self, headlines: list[str]) -> list[float]:
        """P(positive) - P(negative) for each headline, from -1 to +1."""
        keys = [hashlib.sha256(f"{REVISION}\n{h}".encode()).hexdigest() for h in headlines]
        saved = self._read(keys)
        new = {k: h for k, h in zip(keys, headlines, strict=True) if k not in saved}
        if new:
            scores = dict(zip(new, self._run(list(new.values())), strict=True))
            self._write(scores)
            saved |= scores
        return [saved[k] for k in keys]

    def _run(self, headlines: list[str]) -> list[float]:
        if self._model is None:
            self._model = _load(self._folder)
        return self._model(headlines)

    def _read(self, keys: list[str]) -> dict[str, float]:
        with self._database.connect() as db:
            rows = [
                db.execute("SELECT key, score FROM sentiment WHERE key=?", (k,)).fetchone()
                for k in set(keys)
            ]
        return dict(row for row in rows if row)

    def _write(self, scores: dict[str, float]) -> None:
        with self._database.connect() as db:
            db.execute("BEGIN")
            db.executemany("INSERT OR REPLACE INTO sentiment VALUES (?, ?)", scores.items())
            db.execute("COMMIT")


def _load(folder: Path) -> Callable[[list[str]], list[float]]:
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
    try:
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        from transformers.utils import logging
    except ImportError as error:
        raise SentimentUnavailable(f"FinBERT needs {error.name}, which isn't installed") from None
    logging.set_verbosity_error()
    logging.disable_progress_bar()

    def fetch(offline: bool):
        options = {"revision": REVISION, "cache_dir": folder, "local_files_only": offline}
        tokenizer = AutoTokenizer.from_pretrained(MODEL, **options)
        # safetensors files hold only numbers, so loading one can't run code.
        model = AutoModelForSequenceClassification.from_pretrained(
            MODEL, use_safetensors=True, **options
        )
        return tokenizer, model.eval()

    try:
        tokenizer, model = fetch(offline=True)
    except (OSError, ValueError):
        print("Downloading FinBERT from Hugging Face (about 440 MB, once)...", file=sys.stderr)
        try:
            tokenizer, model = fetch(offline=False)
        except Exception as error:  # noqa: BLE001 - many libraries can fail here
            raise SentimentUnavailable(
                f"FinBERT couldn't be downloaded ({type(error).__name__})"
            ) from None

    labels = {name.lower(): i for i, name in model.config.id2label.items()}
    positive, negative = labels["positive"], labels["negative"]

    def score(headlines: list[str]) -> list[float]:
        scores = []
        for start in range(0, len(headlines), BATCH):
            batch = tokenizer(
                headlines[start : start + BATCH],
                padding=True,
                truncation=True,
                max_length=512,
                return_tensors="pt",
            )
            with torch.inference_mode():
                chances = model(**batch).logits.softmax(dim=-1)
            scores += (chances[:, positive] - chances[:, negative]).tolist()
        return scores

    return score
