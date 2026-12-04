"""Loads and applies the NumPy model exported by the Week 5 notebook."""
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from app.retrieval.learned_feed import FEATURES

DEFAULT_MODEL_PATH = (
    Path(__file__).resolve().parents[1] / "models" / "like_model.npz"
)


@dataclass(frozen=True)
class NumpyLikeModel:
    W1: NDArray[np.float64]
    b1: NDArray[np.float64]
    W2: NDArray[np.float64]
    b2: NDArray[np.float64]
    mu: NDArray[np.float64]
    sd: NDArray[np.float64]
    half_life_days: float
    popularity_days: int
    activity_cap: int
    age_cap_days: int

    @classmethod
    def load(cls, path: Path = DEFAULT_MODEL_PATH) -> "NumpyLikeModel":
        with np.load(path, allow_pickle=False) as data:
            features = tuple(str(value) for value in data["features"].tolist())
            if features != FEATURES:
                raise ValueError(
                    f"model features must be {FEATURES}, got {features}"
                )

            model = cls(
                W1=np.array(data["W1"], dtype=np.float64),
                b1=np.array(data["b1"], dtype=np.float64),
                W2=np.array(data["W2"], dtype=np.float64),
                b2=np.array(data["b2"], dtype=np.float64),
                mu=np.array(data["mu"], dtype=np.float64),
                sd=np.array(data["sd"], dtype=np.float64),
                half_life_days=float(data["half_life_days"].item()),
                popularity_days=int(data["popularity_days"].item()),
                activity_cap=int(data["activity_cap"].item()),
                age_cap_days=int(data["age_cap_days"].item()),
            )

        hidden_size = model.W1.shape[1] if model.W1.ndim == 2 else 0
        if (
            hidden_size <= 0
            or model.W1.shape[0] != len(FEATURES)
            or model.b1.shape != (hidden_size,)
            or model.W2.shape != (hidden_size, 1)
            or model.b2.shape != (1,)
            or model.mu.shape != (len(FEATURES),)
            or model.sd.shape != (len(FEATURES),)
        ):
            raise ValueError("learned feed model has incompatible parameter shapes")
        if not all(
            np.isfinite(array).all()
            for array in (model.W1, model.b1, model.W2, model.b2, model.mu, model.sd)
        ):
            raise ValueError("learned feed model contains non-finite parameters")
        if np.any(model.sd <= 0):
            raise ValueError("learned feed model standard deviations must be positive")
        if min(
            model.half_life_days,
            model.popularity_days,
            model.activity_cap,
            model.age_cap_days,
        ) <= 0:
            raise ValueError("learned feed model feature constants must be positive")
        return model

    def predict(
        self, features: NDArray[np.float64]
    ) -> NDArray[np.float64]:
        """Return P(like) for rows of raw features in the saved feature order."""
        values = np.asarray(features, dtype=np.float64)
        if values.ndim != 2 or values.shape[1] != len(FEATURES):
            raise ValueError(
                f"features must have shape (n, {len(FEATURES)})"
            )
        if not np.isfinite(values).all():
            raise ValueError("features must contain only finite numbers")

        normalized = (values - self.mu) / self.sd
        hidden = np.tanh(normalized @ self.W1 + self.b1)
        logits = (hidden @ self.W2 + self.b2)[:, 0]
        logits = np.clip(logits, -60.0, 60.0)
        return 1.0 / (1.0 + np.exp(-logits))
