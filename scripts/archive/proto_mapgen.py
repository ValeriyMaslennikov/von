"""Prototype: real-scale planetary map generation (design probe, not deliverable).

Benchmarks sphere-noise rendering at map resolution, PNG size with stdlib zlib,
and the Mercator reprojection. Informs MAP_W / format choices for mapgen.py.
"""

from __future__ import annotations

import time
import zlib
import struct

import numpy as np

from vnp_sim.core.rng import RngRegistry, stream_seed
from vnp_sim.world import terrain as tm


def value_noise(points: np.ndarray, scale: int, rng) -> np.ndarray:
    lattice = rng.random((2 * scale + 2, 2 * scale + 2, 2 * scale + 2)).astype(np.float32)
    q = points * scale + scale + 1.0
    i = np.floor(q).astype(np.int32)
    f = q - i
    u = tm._fade(f[:, 0])
    v = tm._fade(f[:, 1])
    w = tm._fade(f[:, 2])

    def c(dx, dy, dz):
        return lattice[i[:, 0] + dx, i[:, 1] + dy, i[:, 2] + dz]

    x00 = c(0, 0, 0) * (1 - u) + c(1, 0, 0) * u
    x10 = c(0, 1, 0) * (1 - u) + c(1, 1, 0) * u
    x01 = c(0, 0, 1) * (1 - u) + c(1, 0, 1) * u
    x11 = c(0, 1, 1) * (1 - u) + c(1, 1, 1) * u
    y0 = x00 * (1 - v) + x10 * v
    y1 = x01 * (1 - v) + x11 * v
    return y0 * (1 - w) + y1 * w


def sphere_points(w: int, h: int) -> np.ndarray:
    lon = (np.arange(w) + 0.5) / w * 2 * np.pi - np.pi
    lat = np.pi / 2 - (np.arange(h) + 0.5) / h * np.pi
    lon_g, lat_g = np.meshgrid(lon, lat, indexing="ij")
    cos_lat = np.cos(lat_g)
    return np.stack([cos_lat * np.cos(lon_g), np.sin(lat_g), cos_lat * np.sin(lon_g)], axis=-1).reshape(-1, 3)


def png_rgb(rgb: np.ndarray, level: int = 9) -> bytes:
    h, w, _ = rgb.shape
    raw = b"".join(
        b"\x00" + rgb[y].tobytes() for y in range(h)
    )
    def chunk(tag: bytes, data: bytes) -> bytes:
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw, level)) + chunk(b"IEND", b""))


def main() -> None:
    params = tm.SurfaceParams(radius_km=2600.0, gravity_ms2=3.1, temp_c=-40.0)
    for W in (2048, 4096):
        H = W // 2
        t0 = time.perf_counter()
        pts = sphere_points(W, H)
        rngs = RngRegistry(stream_seed(42, "surface:sol-p2"))
        total = sum(a for _, a in tm._OCTAVES)
        fbm = np.zeros(pts.shape[0], dtype=np.float32)
        octs = tm._OCTAVES + ((96, 0.04),)
        total = sum(a for _, a in octs)
        for n, (scale, amp) in enumerate(octs):
            t1 = time.perf_counter()
            fbm += (amp / total) * value_noise(pts, scale, rngs.get(f"terrain:oct{n}"))
            t2 = time.perf_counter()
            if W == 4096:
                print(f"  octave {scale}: {t2-t1:.2f}s lattice={2*scale+2}^3")
        fbm -= fbm.mean()
        fbm /= fbm.std()
        heights = (fbm * tm.relief_km_for(params.gravity_ms2) * 0.18).reshape(W, H)
        t_gen = time.perf_counter() - t0
        # hillshade
        t0 = time.perf_counter()
        px_km = 2 * np.pi * params.radius_km / W
        lat_rad = np.pi / 2 - (np.arange(H) + 0.5) / H * np.pi
        lon_km = np.maximum(0.2, px_km * np.cos(lat_rad))
        gy = np.gradient(heights, px_km, axis=1)
        gx = np.zeros_like(heights)
        gx[:, :-1] = (heights[:, 1:] - heights[:, :-1]) / lon_km[None, :-1]
        gx[:, -1] = gx[:, -2]
        slope = np.sqrt(gx * gx + gy * gy)
        shade = np.clip(0.62 + 3.0 * (gx * 0.6 + gy * 0.5) - 0.15 * slope, 0.25, 1.15)
        t_shade = time.perf_counter() - t0
        # colors: rocky palette by normalized height
        t0 = time.perf_counter()
        h_norm = np.clip(
            (heights - heights.min()) / max(1e-6, float(heights.max() - heights.min())), 0, 1
        )
        pal = np.array([[0.72, 0.66, 0.53], [0.56, 0.48, 0.33], [0.43, 0.41, 0.38],
                        [0.18, 0.17, 0.19], [0.87, 0.91, 0.95]])
        idx = np.clip((h_norm * 4.2).astype(np.int32), 0, 4)
        rgb = (pal[idx] * shade[..., None] * 255).astype(np.uint8)
        # mare darkening
        mare_n = value_noise(pts, tm._MARE_SCALE, rngs.get("terrain:mare")).reshape(W, H)
        mare = mare_n > np.quantile(mare_n, 1 - tm._MARE_SHARE)
        rgb[mare] = (rgb[mare] * np.array([0.82, 0.82, 0.88])).astype(np.uint8)
        t_color = time.perf_counter() - t0
        t0 = time.perf_counter()
        data = png_rgb(rgb)
        t_png = time.perf_counter() - t0
        print(
            f"W={W}: gen={t_gen:.1f}s shade={t_shade:.2f}s color={t_color:.2f}s "
            f"png={len(data)/1e6:.2f}MB (b64 {len(data)*4/3/1e6:.1f}MB) "
            f"km/px={px_km:.1f} heights[{heights.min():.1f},{heights.max():.1f}]km"
        )
        import pathlib
        pathlib.Path(f"/tmp/map_proto_{W}.png").write_bytes(data)
        del pts, fbm, heights


if __name__ == "__main__":
    main()
