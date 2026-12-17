"""Render visual evidence: the survey chart and a 3D-section preview.

Outputs to /home/z/my-project/download/:
  - von_map_<planet>.png   the true-scale Mercator chart the client displays
  - von_region_<planet>.png shaded-relief preview of the local 3D section
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

# Fallback for running with a system python instead of `uv run` (the
# editable venv makes this redundant there): the repo root is the parent
# of this script directory. The old hardcoded /home/z/my-project/von path
# pointed at a directory that no longer exists (cleanup 2026-12-17).
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vnp_sim.universe.sim import SimState
from vnp_sim.world import mapgen
from vnp_sim.world.mapgen import encode_png_rgb

OUT = Path("/home/z/my-project/download")


def _up_png(png: bytes, name: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_bytes(png)
    print(f"wrote {OUT / name} ({len(png) / 1e6:.2f} MB)")


def _region_preview(surface, seed, planet_id, cx, cy, name: str) -> None:
    patch = mapgen.region_patch(surface, seed, planet_id, cx, cy)
    n = patch["n"]
    heights = np.array(patch["heights"], dtype=np.float32)  # (n, n) km
    terrain = np.array(patch["terrain"], dtype=np.int32)
    sub_km = patch["sub_km"]
    # Slope shading (sun from WNW) on the true-aspect heights.
    gx = np.gradient(heights, sub_km, axis=0)
    gy = np.gradient(heights, sub_km, axis=1)
    slope = np.sqrt(gx * gx + gy * gy)
    shade = np.clip(1.0 + 3.0 * (gx * 0.6 + gy * 0.5) - 0.3 * slope, 0.55, 1.15)
    landscape = patch["landscape"]
    palette = np.array(mapgen._PALETTES.get(landscape, mapgen._PALETTES["rocky"]))
    base = palette[np.clip(terrain, 0, 4)]
    h_lo, h_hi = float(heights.min()), float(heights.max())
    h_norm = (heights - h_lo) / max(1e-6, h_hi - h_lo)
    col = base * (0.55 + 0.45 * h_norm[..., None]) * shade[..., None]
    col = np.clip(col, 0.0, 1.0)  # no overexposed white blocks on bright peaks
    rgb = (col * 255).astype(np.uint8)
    # Ore cells: tint by the field's kind (uint8 scale) so the section shows
    # the dig sites. The 2026-12-16 QA night found this script on the OLD
    # region_patch API (the `deposits`/`x0`/`span` keys are gone -- the
    # current patch returns the per-subcell `ore` grid of field ids,
    # -1 = barren). The tint now follows the grid: every ore subcell gets
    # its field's kind color, the same source the client's stream uses.
    ore = np.array(patch["ore"], dtype=np.int32)  # (n, n) field ids
    kind_rgb_by_id = {
        f.id: np.array(mapgen._KIND_RGB[f.kind]) * 255.0
        for f in surface.deposit_fields
    }
    ore_mask = ore >= 0
    ore_count = int(ore_mask.sum())
    if ore_count:
        # vectorized tint: build a lookup per subcell id and blend once
        lut = np.zeros((n, n, 3), dtype=np.float32)
        for oid, krgb in kind_rgb_by_id.items():
            m = ore == oid
            if m.any():
                lut[m] = krgb
        rgb = np.where(
            ore_mask[..., None],
            (rgb.astype(np.float32) * 0.45 + lut * 0.55).astype(np.uint8),
            rgb,
        )
    # Transpose to image rows (east = x axis of the image) and upscale x8
    # (nearest) so the section preview stays readable.
    img = np.transpose(rgb, (1, 0, 2)).repeat(8, axis=0).repeat(8, axis=1)
    _up_png(encode_png_rgb(np.ascontiguousarray(img), level=6), name)
    print(f"  section: {patch['patch_km']:.0f} km, subcell {sub_km:.2f} km, "
          f"heights {h_lo:.1f}..{h_hi:.1f} km, "
          f"ore subcells={ore_count}/{n * n}")


def main() -> int:
    sim = SimState.create(seed=42)
    jobs = [
        ("sol-p2", "von_map_sol-p2.png", "von_region_sol-p2.png"),
        ("sol-p1", "von_map_sol-p1.png", "von_region_sol-p1.png"),
        ("alpha-cen-p1", "von_map_alpha-cen-p1.png", "von_region_alpha-cen-p1.png"),
    ]
    for planet_id, map_name, region_name in jobs:
        surface = sim.get_surface(planet_id)
        png, meta = mapgen.generate_map(surface, sim.seed, planet_id)
        _up_png(png, map_name)
        print(f"  {planet_id}: R={surface.params.radius_km:.0f} km "
              f"g={surface.params.gravity_ms2:.2f} m/s2 T={surface.params.temp_c:.0f}C "
              f"{meta['km_per_px']:.1f} km/px {surface.params.landscape}")
        cx, cy = surface.landing_site
        _region_preview(surface, sim.seed, planet_id, cx, cy, region_name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
