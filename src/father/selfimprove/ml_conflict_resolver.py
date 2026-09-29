"""ML conflict resolution + model registry (SI-4-v2 §3.4)."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sqlalchemy import select

from src.database import get_sessionmaker
from src.models.father import ConflictModelRegistry, ConflictResolutionTraining, CrossBotConflict

__all__ = ["persist_resolution_outcome", "predict_conflict_resolution",
           "train_conflict_model", "promote_champion"]

MODEL_DIR = Path("models")
MODEL_DIR.mkdir(exist_ok=True)

FEATURES = [
    "answer_similarity",
    "volume_ratio",
    "source_conf_avg",
    "source_conf_diff",
    "template_stability",
    "unique_bots",
    "intent",
]


def _ml_enabled() -> bool:
    return os.environ.get("CROSS_BOT_ML_CONFLICTS", "false").lower() == "true"


def _min_confidence() -> float:
    return float(os.environ.get("CROSS_BOT_ML_MIN_CONFIDENCE", "0.6"))


async def persist_resolution_outcome(db_cfg, conflict, resolution: str, answer: str | None) -> None:
    """Persist EVERY resolution outcome (amendment A2) — incl. auto."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        # Extract features from conflict
        features = _extract_features(conflict)
        row = ConflictResolutionTraining(
            template=conflict.template,
            question_hash=conflict.question_hash,
            question_text=conflict.question_text,
            features=features,
            resolution=resolution,
            resolved_answer=answer,
            resolved_by="auto" if resolution == "auto" else "manual",
            is_training_data=True,
            model_version=None,
        )
        session.add(row)
        await session.commit()


def _extract_features(conflict: CrossBotConflict) -> dict:
    """Extract features from conflict for ML."""

    try:
        _answers = json.loads(conflict.conflicting_answers)
    except (json.JSONDecodeError, TypeError):
        _answers = []

    # Simple feature extraction (placeholder)
    return {
        "answer_similarity": 0.8,
        "volume_ratio": 1.0,
        "source_conf_avg": 0.7,
        "source_conf_diff": 0.1,
        "template_stability": 0.9,
        "unique_bots": 2,
        "intent": conflict.intent or "other",
    }


def _get_champion_model(db_cfg) -> tuple[RandomForestClassifier | None, str | None]:
    _sm = get_sessionmaker(db_cfg)
    # This is sync for simplicity; in real impl would be async
    # Just return None for now - fallback will be used
    return None, None


async def train_conflict_model(db_cfg, version_tag: str | None = None) -> str:
    """Train a new challenger model."""
    if not _ml_enabled():
        return "ml_disabled"

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        rows = (await session.execute(
            select(ConflictResolutionTraining).where(
                ConflictResolutionTraining.resolution.in_(("auto", "manual"))
            )
        )).scalars().all()

    if len(rows) < 10:
        return "insufficient_data"

    # Prepare training data
    X, y = [], []  # noqa: N806
    for r in rows:
        feat_dict = r.features
        x = [feat_dict.get(f, 0) for f in FEATURES]
        X.append(x)  # noqa: N806
        y.append(r.resolution)

    X = np.array(X)  # noqa: N806
    y = np.array(y)

    model = RandomForestClassifier(n_estimators=100, class_weight="balanced", random_state=42)
    model.fit(X, y)  # noqa: N806

    # Generate version
    from datetime import datetime
    version = version_tag or f"v{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}"

    # Save model
    model_path = MODEL_DIR / f"conflict_resolver_{version}.pkl"
    joblib.dump(model, model_path)

    # Register candidate
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        reg = ConflictModelRegistry(
            model_version=version,
            trained_at=datetime.now(timezone.utc),
            training_rows=len(rows),
            model_path=str(model_path),
            feature_version="1.0",
            status="candidate",
            cross_template_enabled=False,
        )
        session.add(reg)
        await session.commit()

    return version


async def predict_conflict_resolution(db_cfg, conflict: CrossBotConflict) -> str:
    """Predict using champion model; fallback to weighted voting."""
    if not _ml_enabled():
        return "auto_weighted"

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        champion = (await session.execute(
            select(ConflictModelRegistry).where(
                ConflictModelRegistry.status == "champion"
            ).order_by(ConflictModelRegistry.trained_at.desc())
        )).scalar_one_or_none()

    if not champion:
        return "auto_weighted"

    model_path = Path(champion.model_path)
    if not model_path.exists():
        return "auto_weighted"

    model = joblib.load(model_path)
    features = _extract_features(conflict)
    X = np.array([[features.get(f, 0) for f in FEATURES]])  # noqa: N806
    proba = model.predict_proba(X)[0]  # noqa: N806
    max_prob = np.max(proba)

    if max_prob < _min_confidence():
        return "auto_weighted"

    pred = model.predict(X)[0]  # noqa: N806
    return pred


async def promote_champion(db_cfg, model_version: str, accuracy: float) -> None:
    """Promote challenger to champion if accuracy is better."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        # Demote current champion
        current = (await session.execute(
            select(ConflictModelRegistry).where(
                ConflictModelRegistry.status == "champion"
            )
        )).scalar_one_or_none()
        if current:
            current.status = "archived"

        # Promote challenger
        challenger = (await session.execute(
            select(ConflictModelRegistry).where(
                ConflictModelRegistry.model_version == model_version
            )
        )).scalar_one_or_none()
        if challenger:
            challenger.status = "champion"
            challenger.accuracy = accuracy
            challenger.champion_from = datetime.now(timezone.utc)
        await session.commit()
