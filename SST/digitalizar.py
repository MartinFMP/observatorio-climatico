"""Approximate the 90W-80W equatorial section from the original NOAA PPT raster.

This is not the regional Niño 1+2 index. Colors represent intervals, not exact
measurements. Saturated colors yield a bound rather than an invented midpoint.
"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent / "ppt"
CALIBRATED_SHA256 = "52dfca1c3dbc26f67e14f307b5cb7ecdb76ef5c187a3b3ec6fbc29a9a4cf7400"
COLORS = np.array([(45, 30, 165), (20, 100, 210), (40, 130, 240),
                   (80, 165, 245), (150, 210, 250), (225, 255, 255),
                   (255, 255, 255), (255, 250, 170), (255, 192, 60),
                   (255, 96, 0), (225, 20, 0), (165, 0, 0), (230, 112, 112)])
LOWER = np.array([-np.inf, -8, -6, -4, -2, -1, -.5, .5, 1, 2, 4, 6, 8])
UPPER = np.array([-8, -6, -4, -2, -1, -.5, .5, 1, 2, 4, 6, 8, np.inf])
MIDPOINT = np.array([-8, -7, -5, -3, -1.5, -.75, 0, .75, 1.5, 3, 5, 7, 8])


def aggregate_pixels(pixels, weights=None, tolerance=24, min_coverage=.9):
    pixels = np.asarray(pixels, dtype=float)
    if pixels.ndim != 3 or pixels.shape[2] != 3 or not np.isfinite(pixels).all():
        raise ValueError("Se requiere una matriz RGB finita")
    weights = np.ones(pixels.shape[:2]) if weights is None else np.asarray(weights, dtype=float)
    if weights.shape != pixels.shape[:2] or not np.isfinite(weights).all() or (weights < 0).any() or weights.sum() <= 0:
        raise ValueError("Pesos de pixeles invalidos")
    distances = np.linalg.norm(pixels[:, :, None, :] - COLORS, axis=-1)
    classified = distances.min(axis=-1) <= tolerance
    coverage = float(weights[classified].sum() / weights.sum())
    if coverage < min_coverage:
        raise ValueError(f"Cobertura de color insuficiente: {coverage:.3f}")
    indices = distances.argmin(axis=-1)[classified]
    valid_weights = weights[classified]
    fractions = np.bincount(indices, weights=valid_weights, minlength=len(COLORS)) / valid_weights.sum()
    active = fractions > 0
    low_open = bool(fractions[0] > 0)
    high_open = bool(fractions[-1] > 0)
    lower_bound = None if low_open else float(fractions[active] @ LOWER[active])
    upper_bound = None if high_open else float(fractions[active] @ UPPER[active])
    kind = "unbounded" if low_open and high_open else "lower_bound" if high_open else "upper_bound" if low_open else "midpoint"
    value = None if kind == "unbounded" else lower_bound if high_open else upper_bound if low_open else float(fractions @ MIDPOINT)
    return {
        "value": value, "estimate_kind": kind,
        "lower_bound": lower_bound, "upper_bound": upper_bound,
        "censored_low": low_open, "censored_high": high_open,
        "saturated_fraction": float(fractions[0] + fractions[-1]),
        "coverage_classified": coverage,
        "bin_fractions": [float(value) for value in fractions],
    }


def digitize_current(directory=ROOT):
    directory = Path(directory)
    metadata = json.loads((directory / "metadata.json").read_text(encoding="utf-8"))
    path = directory / "subsuperficial_pentada.png"
    if hashlib.sha256(path.read_bytes()).hexdigest() != CALIBRATED_SHA256:
        raise ValueError("Figura nueva: verificar ejes, margenes y paleta antes de digitalizar")
    if metadata.get("image_sha256") != CALIBRATED_SHA256 or metadata.get("pentad_center") != "2026-10-15":
        raise ValueError("Metadatos incompatibles con la figura calibrada")
    image = np.asarray(Image.open(path).convert("RGB"))
    if image.shape != (800, 618, 3):
        raise ValueError("Dimensiones de figura no calibradas")
    # Frame: x72=130E, x545=80W; y72=0m, y203=300m.
    # x541:545 is a known blank plot margin, not a near-zero observation.
    # Remove frame/antialiased outer rows; keep white as the genuine central bin
    # everywhere within the calibrated support. Fractional pixel areas preserve
    # the requested longitude/depth boundaries without resampling the raster.
    left = 72 + (270 - 130) / (280 - 130) * (545 - 72)
    x = np.arange(513, 541)
    y = np.arange(74, 202)
    xweights = np.maximum(0, np.minimum(x + 1, 545) - np.maximum(x, left))
    layers = {}
    for start in range(0, 300, 50):
        top, bottom = 72 + start / 300 * 131, 72 + (start + 50) / 300 * 131
        yweights = np.maximum(0, np.minimum(y + 1, bottom) - np.maximum(y, top))
        weights = yweights[:, None] * xweights[None, :]
        result = aggregate_pixels(image[74:202, 513:541], weights)
        physical_area = (545 - left) * (bottom - top)
        layers[f"{start}-{start + 50}"] = {"depth_from_m": start, "depth_to_m": start + 50,
                       **result,
                       "coverage_requested": float(weights.sum() / physical_area * result["coverage_classified"])}
    return {
        "region_type": "equatorial_section_estimate",
        "label": "Corte Ecuatorial Aproximado (90°O-80°O)",
        "longitude": "90°O-80°O",
        "pentad_center": metadata["pentad_center"],
        "report_date": metadata["report_date"],
        "ppt_url": metadata["ppt_url"],
        "source_image_sha256": CALIBRATED_SHA256,
        "climatology": "No especificada en la diapositiva; no homologada a 1991-2020",
        "method": "Area de pixeles por intervalo de color; puntos medios si todos los intervalos son cerrados. Saturacion positiva: limite inferior ponderado, sin limite superior finito; saturacion negativa: limite superior. Ambos extremos abiertos: valor no identificable",
        "bounds_scope": "Intervalos de color de pixeles clasificados, no intervalo de confianza ni limites de toda la region",
        "limitations": "Corte ecuatorial; no promedio regional Niño 1+2. Se excluyen margen blanco exterior, marco, rejilla y pixeles sin color identificable. No es promedio mensual.",
        "calibration": {"frame": [72, 72, 545, 203], "support": [513, 74, 541, 202],
                        "rgb_distance_tolerance": 24, "min_classification_coverage": .9,
                        "longitude_from_w": 90, "longitude_to_w": 80,
                        "palette_rgb": COLORS.tolist(),
                        "palette_lower": [None if not np.isfinite(v) else float(v) for v in LOWER],
                        "palette_upper": [None if not np.isfinite(v) else float(v) for v in UPPER]},
        "layers": layers,
    }


def export_estimate(directory=ROOT):
    directory = Path(directory)
    result = digitize_current(directory)
    (directory / "estimacion_corte.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    fields = [key for key in next(iter(result["layers"].values())) if key != "bin_fractions"]
    with (directory / "estimacion_corte.csv").open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=["pentad_center", *fields])
        writer.writeheader()
        writer.writerows({"pentad_center": result["pentad_center"], **{key: row[key] for key in fields}} for row in result["layers"].values())
    return result


if __name__ == "__main__":
    print(json.dumps(export_estimate(), ensure_ascii=False, indent=2, allow_nan=False))
