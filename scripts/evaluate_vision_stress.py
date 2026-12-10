#!/usr/bin/env python3
"""Measure the deterministic image baseline on deliberately hard, synthetic views.

This is a stress test, not a training or tuning set. It exists to expose the
known limits of red-region segmentation: whole red cars, grey dents and small
red objects in the scene. It is executed once and reported as-is.
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import cairosvg
from PIL import Image, ImageDraw

from vericlaim.agents.vision import analyse_pixels

OUT = ROOT / "data" / "vision-stress"
RESULTS = ROOT / "results"
SHOTS = ROOT / "docs" / "screenshots"


def car_svg(body: str, damage: str = "", extra: str = "") -> str:
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="600" height="350" viewBox="0 0 600 350">
  <rect width="600" height="350" fill="#f4f5f7"/>
  <rect x="90" y="200" width="420" height="70" rx="20" fill="{body}" stroke="#263238" stroke-width="3"/>
  <path d="M150 200 L190 145 L400 145 L450 200 Z" fill="{body}" stroke="#263238" stroke-width="3"/>
  <path d="M205 158 L235 158 L235 196 L180 196 Z" fill="#263238" opacity=".85"/>
  <path d="M255 158 L355 158 L370 196 L255 196 Z" fill="#263238" opacity=".85"/>
  <circle cx="185" cy="270" r="30" fill="#263238"/><circle cx="185" cy="270" r="13" fill="#9aa4ad"/>
  <circle cx="430" cy="270" r="30" fill="#263238"/><circle cx="430" cy="270" r="13" fill="#9aa4ad"/>
  {damage}
  {extra}
</svg>'''


CASES = {
    "white-car-localised-red-damage": {
        "expected_damage": True,
        "description": "White car with a localized red damage patch on the door (true positive expected).",
        "svg": car_svg("#f0f1f3", '<path d="M270 215 L330 212 L338 245 L276 250 Z" fill="#d62828"/>'),
    },
    "white-car-clear": {
        "expected_damage": False,
        "description": "White car with no damage (true negative expected).",
        "svg": car_svg("#f0f1f3"),
    },
    "red-car-clear": {
        "expected_damage": False,
        "description": "Entirely red car with no damage; the paint guard should suppress a false positive (true negative expected).",
        "svg": car_svg("#c0392b"),
    },
    "red-car-with-damage": {
        "expected_damage": True,
        "description": "Red car with a dark dent; the paint guard may hide the damage (false negative expected).",
        "svg": car_svg("#c0392b", '<path d="M270 215 L330 212 L338 245 L276 250 Z" fill="#6b1d17" stroke="#3a0f0b" stroke-width="3"/>'),
    },
    "white-car-grey-dent": {
        "expected_damage": True,
        "description": "White car with a grey dent and no red pigment (false negative expected).",
        "svg": car_svg("#f0f1f3", '<path d="M270 215 L330 212 L338 245 L276 250 Z" fill="#8d8d8d" stroke="#666" stroke-width="3"/>'),
    },
    "white-car-red-cone": {
        "expected_damage": False,
        "description": "Undamaged white car with a small red traffic cone in the scene (false positive expected).",
        "svg": car_svg("#f0f1f3", extra='<polygon points="470,310 490,235 510,310" fill="#d62828"/><rect x="470" y="300" width="40" height="10" fill="#d62828"/>'),
    },
}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    RESULTS.mkdir(parents=True, exist_ok=True)
    SHOTS.mkdir(parents=True, exist_ok=True)
    rows = []
    thumbnails = []
    for name, spec in CASES.items():
        svg_path = OUT / f"{name}.svg"
        svg_path.write_text(spec["svg"], encoding="utf-8")
        png = cairosvg.svg2png(bytestring=spec["svg"].encode(), output_width=600)
        with Image.open(io.BytesIO(png)) as image:
            rgb = image.convert("RGB")
            prediction = analyse_pixels(rgb)
            thumbnails.append((name, rgb.copy(), spec["expected_damage"], bool(prediction["damage_detected"])))
        predicted = bool(prediction["damage_detected"])
        expected = bool(spec["expected_damage"])
        if expected == predicted:
            outcome = "correct"
        elif predicted:
            outcome = "false_positive"
        else:
            outcome = "false_negative"
        rows.append(
            {
                "name": name,
                "description": spec["description"],
                "expected_damage": expected,
                "predicted_damage": predicted,
                "correct": expected == predicted,
                "outcome": outcome,
                "severity": prediction["severity"],
                "damage_area_pct": prediction["damage_area_pct"],
                "paint_guard": prediction["paint_guard"],
                "method": prediction["method"],
            }
        )

    tp = sum(1 for row in rows if row["expected_damage"] and row["predicted_damage"])
    tn = sum(1 for row in rows if not row["expected_damage"] and not row["predicted_damage"])
    fp = sum(1 for row in rows if not row["expected_damage"] and row["predicted_damage"])
    fn = sum(1 for row in rows if row["expected_damage"] and not row["predicted_damage"])
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    metrics = {
        "cases": len(rows),
        "accuracy": round((tp + tn) / len(rows), 3),
        "precision": round(precision, 3),
        "recall": round(recall, 3),
        "f1": round(f1, 3),
        "tp": tp,
        "tn": tn,
        "fp": fp,
        "fn": fn,
    }
    payload = {
        "name": "VeriClaim vision stress test",
        "warning": "Synthetic stress set; it is not a measure of real-photo performance and was not used for training.",
        "metrics": metrics,
        "cases": rows,
    }
    (RESULTS / "vision-stress.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    lines = [
        "# VeriClaim vision stress test",
        "",
        "Deliberately hard synthetic views, executed once. This exposes the limits of the deterministic red-region baseline.",
        "",
        "| Metric | Value |",
        "| --- | ---: |",
        f"| Accuracy | {metrics['accuracy'] * 100:.1f}% |",
        f"| Precision | {metrics['precision'] * 100:.1f}% |",
        f"| Recall | {metrics['recall'] * 100:.1f}% |",
        f"| F1 | {metrics['f1']:.2f} |",
        f"| TP / TN / FP / FN | {tp} / {tn} / {fp} / {fn} |",
        "",
        "| View | Expected | Predicted | Outcome | Red area | Paint guard |",
        "| --- | --- | --- | --- | ---: | --- |",
    ]
    for row in rows:
        lines.append(
            f"| {row['name']} | {'damage' if row['expected_damage'] else 'clear'} | "
            f"{'damage' if row['predicted_damage'] else 'clear'} | {row['outcome']} | "
            f"{row['damage_area_pct']:.2f}% | {row['paint_guard']} |"
        )
    lines += [
        "",
        "The failures are intentional examples for the report: a red car hides a dent, a grey dent has no red signal, and a red traffic cone is misread as damage.",
    ]
    (RESULTS / "vision-stress.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # A compact montage for the README/report.
    tile_w, tile_h = 360, 240
    montage = Image.new("RGB", (tile_w * 3, tile_h * 2 + 36), "#0b1220")
    draw = ImageDraw.Draw(montage)
    for index, (name, image, expected, predicted) in enumerate(thumbnails):
        image.thumbnail((tile_w - 12, tile_h - 38))
        x = (index % 3) * tile_w
        y = (index // 3) * tile_h
        montage.paste(image, (x + 6, y + 26))
        mark = "OK" if expected == predicted else "FAIL"
        draw.text((x + 8, y + 7), f"{name} [{mark}]", fill="#dce6f5")
        draw.text((x + 8, y + tile_h - 12), f"expected={expected} predicted={predicted}", fill="#91a4c2")
    montage.save(SHOTS / "vision-stress.png")

    print(json.dumps(metrics, indent=2))
    for row in rows:
        print(f"{row['name']:34} expected={row['expected_damage']!s:5} predicted={row['predicted_damage']!s:5} {row['outcome']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
