"""Optional YOLO adapter for real photographs.

The hackathon submission does not download model weights or make network calls.
Keep the deterministic red-region baseline as the default. A team with a
licensed VehiDE subset can install ``ultralytics`` locally and implement this
adapter behind the same ``detect`` interface; no raw image is sent to a third
party.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class DamageDetection:
    label: str
    confidence: float
    x1: int
    y1: int
    x2: int
    y2: int


class YoloDamageAdapter:
    """Thin, explicit wrapper; raises instead of silently degrading."""

    def __init__(self, model_path: str | Path, confidence: float = 0.25) -> None:
        self.model_path = str(model_path)
        self.confidence = confidence
        self._model = None

    @property
    def available(self) -> bool:
        try:
            import ultralytics  # noqa: F401
        except ImportError:
            return False
        return Path(self.model_path).exists()

    def load(self):
        if self._model is not None:
            return self._model
        try:
            from ultralytics import YOLO
        except ImportError as exc:
            raise RuntimeError(
                "Install the optional 'ultralytics' package and provide licensed weights."
            ) from exc
        if not Path(self.model_path).exists():
            raise FileNotFoundError(self.model_path)
        self._model = YOLO(self.model_path)
        return self._model

    def detect(self, image_path: str | Path) -> list[DamageDetection]:
        model = self.load()
        results = model(str(image_path), conf=self.confidence, verbose=False)
        detections: list[DamageDetection] = []
        for result in results:
            names = result.names or {}
            for box in result.boxes:
                xyxy = [int(value) for value in box.xyxy[0].tolist()]
                detections.append(
                    DamageDetection(
                        label=str(names.get(int(box.cls[0]), "damage")),
                        confidence=float(box.conf[0]),
                        x1=xyxy[0],
                        y1=xyxy[1],
                        x2=xyxy[2],
                        y2=xyxy[3],
                    )
                )
        return detections
