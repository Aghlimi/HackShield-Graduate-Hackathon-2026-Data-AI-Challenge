"""Vision specialist: localized-damage detection with native SVG metadata support.

The default implementation deliberately avoids a downloaded model so the
hackathon demo is fully reproducible offline. It combines two signals:

1. rendered-pixel analysis (red/rust damage regions with paint-region guards);
2. native SVG/alt metadata (view and panel hints), when present.

`vericlaim/plugins/vision_adapter.py` documents the optional YOLO adapter used
for real photographs; the deterministic baseline remains the fallback.
"""

from __future__ import annotations

import io
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from PIL import Image

from ..models import AgentStatus, AttachmentRef, Evidence, ExtractionField, NormalizedClaim
from ..utils import slugify
from .base import AgentOutcome, timed

DAMAGE_MIN_RATIO = 0.0015
DAMAGE_MAX_RATIO = 0.060
PAINT_GUARD_RATIO = 0.065


def _svg_metadata(path: Path) -> str:
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError:
        return ""
    fragments: list[str] = []
    for tag in ("title", "desc"):
        for node in root.iter():
            if node.tag.split("}")[-1] == tag and node.text:
                fragments.append(node.text.strip())
    for node in root.iter():
        if node.tag.split("}")[-1] == "text" and node.text:
            fragments.append(node.text.strip())
    return " | ".join(dict.fromkeys(item for item in fragments if item))


def _load_svg(path: Path) -> Image.Image:
    try:
        import cairosvg
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("cairosvg is required to render SVG claims") from exc
    png_bytes = cairosvg.svg2png(url=str(path), output_width=600)
    if not png_bytes:
        raise ValueError("SVG renderer returned no pixels")
    return Image.open(io.BytesIO(png_bytes)).convert("RGB")


def _load_raster(path: Path) -> Image.Image:
    with Image.open(path) as image:
        return image.convert("RGB")


def analyse_pixels(image: Image.Image) -> dict[str, object]:
    array = np.asarray(image).astype(np.int16)
    if array.ndim != 3 or array.shape[2] != 3:
        raise ValueError("image is not RGB")
    height, width = array.shape[:2]
    gray_std = float(np.asarray(image.convert("L")).std())
    r, g, b = array[..., 0], array[..., 1], array[..., 2]
    red_mask = (r >= 105) & ((r - g) >= 55) & ((r - b) >= 55) & (g <= 175) & (b <= 175)
    red_pixels = int(red_mask.sum())
    total = max(height * width, 1)
    ratio = red_pixels / total

    ys, xs = np.where(red_mask)
    if xs.size:
        x_span = float((xs.max() - xs.min() + 1) / width)
        y_span = float((ys.max() - ys.min() + 1) / height)
        center_x = float(xs.mean() / width)
        center_y = float(ys.mean() / height)
    else:
        x_span = y_span = center_x = center_y = 0.0

    paint_guard = bool(
        ratio > PAINT_GUARD_RATIO
        or (ratio > 0.02 and x_span > 0.72 and y_span > 0.35)
    )
    damage_detected = bool(DAMAGE_MIN_RATIO <= ratio <= DAMAGE_MAX_RATIO and not paint_guard)
    if ratio < DAMAGE_MIN_RATIO:
        severity = "none"
    elif ratio < 0.005:
        severity = "minor"
    elif ratio < 0.030:
        severity = "moderate"
    else:
        severity = "severe"

    return {
        "damage_detected": damage_detected,
        "damage_area_pct": round(ratio * 100, 3),
        "severity": severity if damage_detected else "none",
        "width": width,
        "height": height,
        "center_x": round(center_x, 3),
        "center_y": round(center_y, 3),
        "paint_guard": paint_guard,
        "gray_std": round(gray_std, 2),
        "method": "red-region-segmentation",
    }


def _view_from_text(text: str) -> str:
    lowered = text.lower()
    if any(token in lowered for token in ("left", "gauche", "lateral", "cote", "côté", "side")):
        if any(token in lowered for token in ("left", "gauche")):
            return "left-side"
        if any(token in lowered for token in ("right", "droite")):
            return "right-side"
        return "side"
    if any(token in lowered for token in ("front", "avant", "bumper", "pare-chocs")):
        return "front"
    if any(token in lowered for token in ("rear", "arriere", "arrière", "back", "tailgate", "coffre")):
        return "rear"
    return "unknown"


def _zone_from_text(text: str, view: str) -> str:
    lowered = text.lower()
    if "portiere" in lowered or "portière" in lowered or "door" in lowered:
        return "front-left door" if view == "left-side" else "door panel"
    if "aile" in lowered or "fender" in lowered or "wing" in lowered:
        return "front-left fender" if view == "left-side" else "fender"
    if "pare-chocs" in lowered or "bumper" in lowered:
        return "front bumper" if view != "rear" else "rear bumper"
    if "capot" in lowered or "hood" in lowered:
        return "hood"
    if "coffre" in lowered or "tailgate" in lowered or "trunk" in lowered:
        return "tailgate"
    return {
        "left-side": "left-side body panel",
        "right-side": "right-side body panel",
        "front": "front body area",
        "rear": "rear body area",
        "side": "side body panel",
    }.get(view, "body area")


def _analyse_attachment(
    attachment: AttachmentRef, used_slugs: dict[str, int]
) -> tuple[list[Evidence], ExtractionField, dict[str, object]]:
    path = Path(attachment.resolved_path)
    if not path.exists():
        raise FileNotFoundError(f"Image not found: {attachment.path}")
    is_svg = path.suffix.lower() == ".svg"
    metadata = _svg_metadata(path) if is_svg else ""
    image = _load_svg(path) if is_svg else _load_raster(path)
    if image.width < 64 or image.height < 64:
        raise ValueError(f"Image is too small for reliable analysis: {image.width}x{image.height}")
    pixels = analyse_pixels(image)
    if float(pixels["gray_std"]) < 2.5:
        raise ValueError("Image is blank or has no usable contrast (low quality)")

    view = _view_from_text(f"{path.name} {metadata}")
    zone = _zone_from_text(f"{path.name} {metadata}", view)
    if view == "unknown" and pixels["damage_detected"]:
        center_x = float(pixels["center_x"])
        view = "left-side" if center_x < 0.5 else "right-side"
        zone = _zone_from_text(f"{path.name} {metadata}", view)
    if view == "unknown":
        view = "unknown"

    slug = slugify(path.stem)
    if slug.startswith("damage-"):
        slug = slug[len("damage-"):]
    used_slugs[slug] = used_slugs.get(slug, 0) + 1
    token = slug if used_slugs[slug] == 1 else f"{slug}-{used_slugs[slug]}"
    damage = bool(pixels["damage_detected"])
    suffix = "-damage" if damage else "-clear"
    evidence_id = f"ev-image-{token}{suffix}"
    confidence = 0.91 if is_svg else (0.66 if damage else 0.61)
    method = "svg-render+red-region-segmentation" if is_svg else "rgb-red-region-segmentation"
    severity = str(pixels["severity"])
    area_pct = float(pixels["damage_area_pct"])
    if damage:
        claim = (
            f"Image {path.name} shows a localized damage signature on {zone} "
            f"({severity} severity, {area_pct:.2f}% of pixels)."
        )
    else:
        claim = (
            f"Image {path.name} shows no localized damage signature on the visible body area "
            f"(view: {view}; red-region ratio {area_pct:.2f}%, below the damage threshold or consistent with paint)."
        )

    evidence = Evidence(
        evidence_id=evidence_id,
        source_type="image",
        source_ref=f"{attachment.path}#{view}",
        claim=claim,
        confidence=confidence,
        attributes={
            "view": view,
            "zone": zone,
            "severity": severity,
            "damage_detected": damage,
            "damage_area_pct": area_pct,
            "paint_guard": pixels["paint_guard"],
            "method": method,
            "image_width": pixels["width"],
            "image_height": pixels["height"],
            "metadata": metadata[:600],
            "sha256": attachment.sha256,
        },
        agent="vision",
    )
    field = ExtractionField(
        field=f"image_severity_{slug}",
        value=severity,
        confidence=confidence,
        source_ref=f"{attachment.path}#{view}",
        evidence_id=evidence_id,
        normalized=severity,
    )
    return [evidence], field, pixels


def run_vision_agent(claim: NormalizedClaim) -> AgentOutcome:
    outcome = AgentOutcome(agent="vision")
    with timed(outcome):
        images = [a for a in claim.attachments if a.media_type == "image"]
        if not images:
            outcome.status = AgentStatus.SKIPPED
            outcome.detail = "No image attachment was supplied."
            return outcome

        evidences: list[Evidence] = []
        fields: list[ExtractionField] = []
        errors: list[str] = []
        used_slugs: dict[str, int] = {}
        analysed = 0
        for attachment in images:
            try:
                image_evidence, field, _ = _analyse_attachment(attachment, used_slugs)
                evidences.extend(image_evidence)
                fields.append(field)
                analysed += 1
            except Exception as exc:
                errors.append(f"image_unreadable:{attachment.path}:{exc}")
                outcome.error_state = "low_quality"
                outcome.status = AgentStatus.PARTIAL

        outcome.evidences = evidences
        outcome.fields = fields
        outcome.errors = errors
        outcome.status = AgentStatus.OK if analysed == len(images) else (AgentStatus.PARTIAL if analysed else AgentStatus.FAILED)
        if not analysed:
            outcome.error_state = outcome.error_state or "low_quality"
        damaged = sum(1 for field in fields if field.value != "none")
        outcome.detail = (
            f"Analysed {analysed}/{len(images)} image(s); {damaged} with a localized damage signature."
        )
    return outcome
