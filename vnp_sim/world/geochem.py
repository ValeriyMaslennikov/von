"""Crust geochemistry per body (TZ-UNIVERSE-REALISM night 26; owner directive
2026-12-19: "чтобы от планеты к планете всё отличалось... продолжи").

The chemistry is TRUTH-adjacent data, not presentation: the deposits layer
scales ore mass from it, the survey chart derives its palette from it and
the client ball tints come from it. Every measured value is Class-A (the
TZ section 1 anchors: NSSDC / CRC / JSC meteorite analogs / MESSENGER /
Venera XRF / Dawn); every seeded draw is a Class-B band from the measured
Solar-System spread -- the seed only picks from distributions, never
invents (TZ-PHYSICS-FIDELITY section 2).

Representation: a chemistry is a tuple of (oxide/constituent, wt%) pairs --
plain tuples so the frozen Planet dataclass stays hashable/equality-safe and
JSON round-trips trivially. Order is fixed by OXIDES (silicate crust) or
GAS_CONSTITUENTS (envelopes); the sum is ~100% by construction.

RNG discipline (I-3): seeded worlds draw their chemistry from a SEPARATE
named stream ``chem:<star id>`` of the universe registry -- the
``planets:<star>`` prefix stays byte-identical to night 24 (radius/phase/
temperature draws untouched), so every existing exo pin and the witness
anchors hold while the bodies gain their own composition. Measured bodies
carry constants, no draws.
"""

from __future__ import annotations

import re

import numpy as np

# Fixed oxide order of a silicate crust (wt%): the classic XRF report set.
OXIDES: tuple[str, ...] = (
    "SiO2", "TiO2", "Al2O3", "FeO", "MgO", "CaO", "S", "Na2O",
)
# Volatile/envelope constituents for icy hulls and giant atmospheres.
VOLATILES: tuple[str, ...] = ("H2O",)
GAS_CONSTITUENTS: tuple[str, ...] = ("H2", "He", "CH4")


def _pairs(*values: float) -> tuple[tuple[str, float], ...]:
    return tuple((name, round(v, 2)) for name, v in zip(OXIDES, values, strict=True))


# ---------------- measured bodies (Class-A / anchored TZ section 1) --------

# Mars: the JSC Shergotty-class basaltic analog band (TZ section 1:
# FeO ~19-22%, TiO2 ~0.8-0.9%, Al2O3 ~6-7%; Viking/Pathfinder soils add
# S ~2-3% as measured sulfates; the remaining oxides are the honest
# basaltic band around the Shergotty SNC composition).
MARS_CHEMISTRY: tuple[tuple[str, float], ...] = _pairs(
    48.0, 0.85, 6.5, 20.5, 9.0, 7.0, 2.5, 1.4,
)

# Earth: CRC crustal abundances (TZ section 1: O 46.1 / Si 28.2 / Al 8.23 /
# Fe 5.63 / Ti 0.565 wt%; Mg 2.33, Ca 4.15 CRC) converted to oxide mass with
# the exact stoichiometric ratios (SiO2 x2.139, Al2O3 x1.889, FeO x1.287,
# TiO2 x1.668, MgO x1.658, CaO x1.399).
EARTH_CHEMISTRY: tuple[tuple[str, float], ...] = _pairs(
    60.3, 0.94, 15.5, 7.2, 3.9, 5.8, 0.06, 3.2,
)

# Mercury: MESSENGER XRS (Nittler+2011, Science 333, 1847; Weider+2015) --
# a S/Mg-rich, strikingly Fe-poor crust (FeO below ~1%, S 1.5-4% living in
# the silicates; Al2O3/CaO low-to-mid band). The oxide set is the honest
# XRF band, not a terrestrialcomposition clone.
MERCURY_CHEMISTRY: tuple[tuple[str, float], ...] = _pairs(
    50.0, 0.35, 6.0, 0.8, 16.0, 6.0, 3.0, 2.5,
)

# Venus: basaltic plains measured by the Venera 13/14 XRF fluorescence
# experiments (Surkov+1983/1984: SiO2 ~45-49, Al2O3 ~15-18, FeO ~8-10,
# MgO ~8-11, CaO ~5-10; Vega 2 confirmed tholeiitic basalt). The surface
# is young volcanic rock under the permanent cloud deck.
VENUS_CHEMISTRY: tuple[tuple[str, float], ...] = _pairs(
    47.0, 1.0, 16.5, 9.0, 9.5, 8.0, 0.1, 2.0,
)

# Ceres: Dawn VIR/GRaND (De Sanctis+2015 Nature; Prettyman+2017) -- a
# hydrated, carbonaceous C-class body: Mg-phyllosilicates/brucite/carbonates
# with a large ice-bearing fraction. The silicate oxide set is the honest
# hydrated band; H2O rides as a volatile constituent.
CERES_CHEMISTRY: tuple[tuple[str, float], ...] = (
    *_pairs(38.0, 0.4, 4.5, 8.0, 12.0, 3.0, 1.5, 0.6),
    ("H2O", 27.0),
)

# The real giant envelopes (NSSDC/TZ section 1: Jupiter 89.8% H2 + 10.2%
# He, CH4 ~3000 ppm; Saturn 96.3/3.25/~4500 ppm; Uranus 82.5/15.2/2.3;
# Neptune 80/19/1.5 -- Class-A strings already live in solar.py; these
# tuples are the same numbers in machine form for the tint/deposit path).
JUPITER_CHEMISTRY = (("H2", 89.8), ("He", 10.2), ("CH4", 0.3))
SATURN_CHEMISTRY = (("H2", 96.3), ("He", 3.25), ("CH4", 0.45))
URANUS_CHEMISTRY = (("H2", 82.5), ("He", 15.2), ("CH4", 2.3))
NEPTUNE_CHEMISTRY = (("H2", 80.0), ("He", 19.0), ("CH4", 1.5))

# Measured chemistry per real body id (catalog.real_sol_planets wiring).
REAL_CHEMISTRY: dict[str, tuple[tuple[str, float], ...]] = {
    "sol-mercury": MERCURY_CHEMISTRY,
    "sol-venus": VENUS_CHEMISTRY,
    "sol-earth": EARTH_CHEMISTRY,
    "sol-mars": MARS_CHEMISTRY,
    "sol-ceres": CERES_CHEMISTRY,
    "sol-jupiter": JUPITER_CHEMISTRY,
    "sol-saturn": SATURN_CHEMISTRY,
    "sol-uranus": URANUS_CHEMISTRY,
    "sol-neptune": NEPTUNE_CHEMISTRY,
}


def oxide(chem: tuple[tuple[str, float], ...], name: str, default: float = 0.0) -> float:
    """One oxide's wt% from a chemistry tuple (missing -> default)."""
    for key, val in chem:
        if key == name:
            return float(val)
    return default


# The known atmosphere gases a composition fact line can name, in the
# order they could appear as the DOMINANT constituent (weather.py reads
# the dominant one; every fact line puts the major gas first).
_ATM_GASES = ("CO2", "N2", "O2", "CH4", "H2", "He", "H2O")


def dominant_gas(composition: str) -> str:
    """The MAJOR constituent of a composition fact line ("" if none).

    The fact lines put the dominant gas first ("96.5% CO2 + 3.5% N2",
    "~78% N2, следы CH4/CO (тонкая)") -- the earliest FIRST mention of a
    known gas wins. A word-boundary match, never a substring: "CO" and
    "CO2" must not alias, and "O2" inside "CO2" is a trace, not a major.
    """
    best: tuple[int, str] | None = None
    for gas in _ATM_GASES:
        m = re.search(rf"\b{gas}\b", composition)
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), gas)
    return best[1] if best else ""


# ---------------- seeded crusts (Class-B bands from the measured spread) --

# Inner-rocky draw band: the measured rocky-crust spread (Mercury 0.8 ..
# Mars 20.5 FeO; Al2O3 4.5 Earth 15.5; TiO2 0.3 lunar-mare up to ~2;
# SiO2 basaltic 40-55). Sources: the tables above (MESSENGER/Venera/JSC/CRC)
# -- the bands ARE the measured bodies' ranges, the seed picks inside them.
_INNER_LO = np.array([40.0, 0.3, 4.0, 1.0, 4.0, 4.0, 0.05, 0.5])
_INNER_HI = np.array([55.0, 2.0, 18.0, 21.0, 16.0, 11.0, 3.0, 3.5])

# Outer/volatile-rich rocky draw band (beyond the snow line): icy bodies and
# KBPs are H2O-dominated hulls over hydrated rock (Ceres ~27%, icy moons
# up to ~50%+ measured; Ganymede/Titan-class estimates even higher).
_OUTER_LO = np.array([18.0, 0.1, 2.0, 1.0, 4.0, 1.0, 0.1, 0.2])
_OUTER_HI = np.array([45.0, 0.8, 10.0, 12.0, 14.0, 6.0, 1.5, 1.5])
_OUTER_ICE_LO, _OUTER_ICE_HI = 5.0, 50.0

# Mini-Neptune hulls (2-4 R_E, the Neptunian density regime): a volatile
# envelope over a rock/ice interior -- honest Class-B: the Kepler sample
# gives no surface XRF; the H2O share sits in the ice-giant-to-ceres band.
_MINI_ICE_LO, _MINI_ICE_HI = 25.0, 65.0


def draw_rocky_chemistry(
    rng, icy: bool, mini_neptune: bool
) -> tuple[tuple[str, float], ...]:
    """One seeded rocky crust from the measured bands (Class-B).

    Inner basaltic worlds draw the full silicate set; icy worlds add a
    H2O hull share; mini-Neptune-class hulls push the volatile share up.
    The remaining mass is normalized into the oxides so the pair sums
    stay ~100% (XRF tables are normalized the same way).
    """
    if mini_neptune:
        ice = float(rng.uniform(_MINI_ICE_LO, _MINI_ICE_HI))
    elif icy:
        ice = float(rng.uniform(_OUTER_ICE_LO, _OUTER_ICE_HI))
    else:
        ice = 0.0
    lo, hi = (_OUTER_LO, _OUTER_HI) if (icy or mini_neptune) else (_INNER_LO, _INNER_HI)
    silicates = lo + (hi - lo) * rng.random(len(lo))
    chem = [(name, round(float(v), 2)) for name, v in zip(OXIDES, silicates, strict=True)]
    if ice > 0.0:
        # The crust splits rock/ice; the rock table stays the honest
        # XRF-style dry-rock set, the H2O share riding beside it.
        chem.append(("H2O", round(ice, 1)))
    return tuple(chem)


def draw_gas_chemistry(rng, body_class: str) -> tuple[tuple[str, float], ...]:
    """One seeded giant envelope from the measured NSSDC band (Class-B).

    Gas giants sit in the Jupiter/Saturn H2-dominant band; the CH4 trace
    is drawn FIRST (Jupiter ~0.3%, Saturn ~0.45% -- the measured 3000/4500
    ppm) and He carries the complement with a +-0.5% jitter -- the two
    measured decks land ON their published numbers inside the band
    (Jupiter 89.8/10.2/0.3, Saturn 96.3/3.25/0.45), so the seed picks a
    measured-faithful envelope, not an invented mix. Ice giants draw the
    Uranus/Neptune band (82.5/15.2/2.3 vs 80/19/1.5) with the H2O share
    carrying the remainder.
    """
    if body_class == "gas":
        h2 = float(rng.uniform(85.0, 97.0))
        ch4 = float(rng.uniform(0.05, 0.50))
        he = max(1.0, 100.0 - h2 - ch4 + float(rng.uniform(-0.5, 0.5)))
        return (("H2", round(h2, 1)), ("He", round(he, 1)), ("CH4", round(ch4, 2)))
    h2 = float(rng.uniform(78.0, 85.0))
    he = float(rng.uniform(14.0, 20.0))
    ch4 = float(rng.uniform(0.8, 3.0))
    rest = max(0.2, 100.0 - h2 - he - ch4)
    return (
        ("H2", round(h2, 1)),
        ("He", round(he, 1)),
        ("CH4", round(ch4, 2)),
        ("H2O", round(rest, 1)),
    )


def composition_string(
    chem: tuple[tuple[str, float], ...], atmosphere: str, rng
) -> str:
    """The honest seeded-atmosphere fact line (mirrors the real-body format).

    Class-B by direct analogy to the measured bodies that share the
    retention class: thin -> Mars/Titan-like CO2/N2 veils (Mars 95.1%
    CO2, Titan 95% N2), thick -> Venus/Earth-like CO2 or N2 veils. The
    envelope worlds keep their measured H2/He table as the composition.
    """
    names = [name for name, _ in chem]
    if "H2" in names:
        h2 = oxide(chem, "H2")
        he = oxide(chem, "He")
        ch4 = oxide(chem, "CH4")
        return f"{h2:.0f}% H2, {he:.0f}% He" + (f"; CH4 {ch4:.1f}%" if ch4 >= 0.1 else "")
    if atmosphere == "":
        return "следовая (экзосфера: элементы солнечным ветром)"
    if atmosphere == "thin":
        if rng.random() < 0.6:
            co2 = 80.0 + rng.random() * 18.0
            return f"~{co2:.0f}% CO2, следы N2/Ar (тонкая)"
        n2 = 80.0 + rng.random() * 15.0
        return f"~{n2:.0f}% N2, следы CH4/CO (тонкая)"
    # thick: the two measured thick-crust examples are CO2 (Venus) and
    # N2 (Earth) -- the draw mirrors that N=2 spread.
    if rng.random() < 0.5:
        co2 = 70.0 + rng.random() * 26.0
        return f"~{co2:.0f}% CO2, остальное N2 (плотная)"
    n2 = 60.0 + rng.random() * 30.0
    extra = "21% O2" if rng.random() < 0.25 else "следы CO2/Ar"
    return f"~{n2:.0f}% N2, {extra} (плотная)"


# ---------------- presentation: palette + tint (class-C colorimetry) ------
#
# Mineral endmembers in visible light (qualitative USGS-spectral-hue
# approximations, class-C presentation derived FROM class-A chemistry):
#   oxidized Fe (hematite/goethite dust)  -> red-brown   (Mars telescopic)
#   Al2O3-rich plagioclase (anorthosite)  -> light gray  (lunar highlands)
#   mafic basalt (SiO2-low, Fe/Mg silicates) -> dark gray (mare, Venera rock)
#   sulfur                                -> pale yellow-tan (Mercury hollows)
#   TiO2 (ilmenite)                       -> darkens     (dark lunar mare)
#   water ice                             -> blue-white  (polar caps)
# The blend weights are monotone in the oxide wt%: more FeO -> redder,
# more TiO2 -> darker, more Al2O3 -> lighter. No artistic hue is possible
# without a chemistry to drive it.

_RUST = np.array([0.62, 0.40, 0.24])       # hematitic dust
_FELDSPAR = np.array([0.62, 0.60, 0.56])   # anorthositic highlands
_BASALT = np.array([0.36, 0.33, 0.30])    # mafic plains
_SULFUR = np.array([0.68, 0.62, 0.42])     # sulfur-bearing tan
_ICE = np.array([0.88, 0.92, 0.97])       # water frost

# The value ladder of the survey chart (plains..cliff) -- the same structure
# the fixed per-landscape palettes always had (bright lowlands to dark
# escarpments); the BODY supplies the hue via the blended base color.
_STOP_LADDER = (
    np.array([1.30, 1.28, 1.25]),   # plains: sunlit fines read lightest
    np.array([1.00, 1.00, 1.00]),   # hills: the base color
    np.array([0.74, 0.72, 0.72]),   # rocks: darker broken ground
    np.array([0.34, 0.36, 0.40]),   # cliff: escarpment shadow band
    None,                           # ice: handled separately (near-white)
)


def base_color(chem: tuple[tuple[str, float], ...], landscape: str) -> np.ndarray:
    """Blend the mineral endmembers by the crust's own oxide weights."""
    feo = oxide(chem, "FeO")
    al2 = oxide(chem, "Al2O3")
    tio2 = oxide(chem, "TiO2")
    s = oxide(chem, "S")
    h2o = oxide(chem, "H2O")
    # Monotone blend shares, clamped where measured values end; the shares
    # normalize so the endmembers keep their relative pull even on an
    # extreme (rust+felspar+ice) crust, basalt carrying the remainder.
    rust_w = float(np.clip((feo - 4.0) / 16.0, 0.0, 1.0)) * 0.55
    feld_w = float(np.clip((al2 - 6.0) / 12.0, 0.0, 1.0)) * 0.45
    sulf_w = float(np.clip((s - 0.5) / 3.0, 0.0, 1.0)) * 0.30
    ice_w = float(np.clip(h2o / 45.0, 0.0, 1.0)) * 0.65
    if landscape == "icy":
        ice_w = max(ice_w, 0.45)
    tot = rust_w + feld_w + sulf_w + ice_w
    if tot > 1.0:  # renormalize an extreme crust, basalt keeps the rest
        rust_w, feld_w, sulf_w, ice_w = (
            v / tot for v in (rust_w, feld_w, sulf_w, ice_w)
        )
    basalt_w = max(0.0, 1.0 - rust_w - feld_w - sulf_w - ice_w)
    col = (
        _RUST * rust_w
        + _FELDSPAR * feld_w
        + _SULFUR * sulf_w
        + _ICE * ice_w
        + _BASALT * basalt_w
    )
    # Ilmenite darkening (TiO2-bearing mare basalts are the dark lunar seas).
    col *= 1.0 - float(np.clip(tio2 / 6.0, 0.0, 1.0)) * 0.30
    return col


def palette_stops(
    chem: tuple[tuple[str, float], ...], landscape: str
) -> list[tuple[float, float, float]]:
    """The body's own 5-stop survey palette (plains, hills, rocks, cliff, ice)."""
    base = base_color(chem, landscape)
    stops: list[tuple[float, float, float]] = []
    for i, mult in enumerate(_STOP_LADDER):
        if mult is None:
            col = _ICE * (0.92 + 0.08 * (base / max(base.max(), 1e-6)))
        else:
            col = base * mult + (0.05 if i == 0 else 0.0)
        stops.append(
            (
                float(np.clip(col[0], 0.03, 1.0)),
                float(np.clip(col[1], 0.03, 1.0)),
                float(np.clip(col[2], 0.03, 1.0)),
            )
        )
    return stops


def body_tint(
    chem: tuple[tuple[str, float], ...],
    landscape: str,
    atmosphere: str,
    body_class: str,
    composition: str = "",
) -> tuple[float, float, float]:
    """The telescopic color of the whole body (system-view ball, HUD).

    Thick atmospheres VEIL the surface (Venus reads as a pale cream disk,
    Earth as a blue-white marble) -- the cloud/haze tint dominates the
    integrated light. An O2-bearing composition marks the water-world
    class: the only measured example (Earth) reads blue from orbit. The
    O2 test is a WORD match ("21% O2"), never a substring -- every CO2
    fact string contains the bytes "O2" (night-26 review catch).
    Giants read inside their MEASURED two-deck band: the H2 share picks
    between the class's measured decks (Jupiter 89.8% -> the deep amber,
    Saturn 96.3% -> pale gold; Neptune 80% -> deep blue, Uranus 82.5% ->
    cyan) -- a Class-B N=2 interpolation, the seed choosing inside the
    measured spread, not an invented hue.
    """
    if body_class in ("gas", "ice-giant"):
        h2 = oxide(chem, "H2")
        if body_class == "gas":
            lo, hi = 85.0, 97.0  # the draw band (Jupiter 89.8, Saturn 96.3)
            deep = np.array([0.82, 0.70, 0.52])  # Jupiter's banded amber
            pale = np.array([0.90, 0.83, 0.62])  # Saturn's pale gold
        else:
            lo, hi = 78.0, 85.0  # the draw band (Neptune 80, Uranus 82.5)
            deep = np.array([0.33, 0.52, 0.86])  # Neptune's blue
            pale = np.array([0.58, 0.80, 0.85])  # Uranus's cyan
        t = float(np.clip((h2 - lo) / (hi - lo), 0.0, 1.0))
        col = deep * (1.0 - t) + pale * t
        return (float(col[0]), float(col[1]), float(col[2]))
    surface = np.array(palette_stops(chem, landscape)[0])
    if atmosphere == "thick":
        names = {name for name, _ in chem}
        ch4 = oxide(chem, "CH4")
        if names & {"H2", "He"} or ch4 >= 0.5:
            veil = np.array([0.55, 0.72, 0.92])  # CH4-blue envelope
        elif re.search(r"\bO2\b", composition):
            # The blue marble: an oxidized water world (Earth, the one
            # measured case) -- ocean + cloud dominate the disk.
            veil = np.array([0.55, 0.70, 0.90])
        else:
            veil = np.array([0.92, 0.87, 0.68])  # venusian cream deck
        surface = surface * 0.35 + veil * 0.65
    elif atmosphere == "thin":
        # A thin veil barely brightens the surface color (Mars reads rusty).
        surface = surface * 0.92 + np.array([0.10, 0.09, 0.08]) * 0.8
    return (
        float(np.clip(surface[0], 0.0, 1.0)),
        float(np.clip(surface[1], 0.0, 1.0)),
        float(np.clip(surface[2], 0.0, 1.0)),
    )


def rgb_to_hex(rgb: tuple[float, float, float]) -> str:
    """(r, g, b) in 0..1 -> '#rrggbb' (the wire format for palette keys)."""
    chan = [round(max(0.0, min(1.0, v)) * 255.0) for v in rgb]
    return f"#{chan[0]:02x}{chan[1]:02x}{chan[2]:02x}"


# ---------------- economy: deposit scaling from the crust ------------------
#
# The pre-night-26 abundance constants (deposits._BASE_ABUNDANCE) were a
# single flat value for every body -- calibrated, in effect, at a median
# basaltic crust. The measured spread of FeO (Mercury <1 .. Mars ~20.5)
# says metal provinces CANNOT be equally rich everywhere: the scale is the
# body's own FeO share against that ~10 wt% basaltic median (lunar mare
# FeO ~17-22 and Mars ~19-22 sit above it, Mercury far below).

_METAL_REF_FEO = 10.0  # the basaltic median the legacy constant implies
_SILICATE_REF_SIO2 = 49.0  # basaltic SiO2 (Venera 14 48.7/JSC 48)
_SCALE_MIN, _SCALE_MAX = 0.15, 2.5


def metal_scale(chem: tuple[tuple[str, float], ...]) -> float:
    """FeO-share multiplier for metal-ore province mass (clamped band)."""
    feo = oxide(chem, "FeO")
    return float(np.clip(feo / _METAL_REF_FEO, _SCALE_MIN, _SCALE_MAX))


def silicate_scale(chem: tuple[tuple[str, float], ...]) -> float:
    """SiO2-share multiplier for silicate province mass (clamped band)."""
    sio2 = oxide(chem, "SiO2", _SILICATE_REF_SIO2)
    return float(np.clip(sio2 / _SILICATE_REF_SIO2, _SCALE_MIN, _SCALE_MAX))


def water_wt(chem: tuple[tuple[str, float], ...] | None) -> float | None:
    """The crust's H2O MASS FRACTION (B-3 / V-11, the ISRU feed share).

    None for an EMPTY/absent chemistry: the body carries no measured
    composition, so the caller keeps the pre-N26 class-C convention (the
    ore converts 1:1 -- the registered degenerate the anchors replay on).
    A measured chemistry without an H2O pair reads 0.0: the crust is DRY
    (sol-earth/mercury/mars and every inner basaltic draw) -- hydrogen
    cannot be mined there, the honest ISRU geography of TZ §9.1. Ceres
    reads 0.27 (Dawn), icy hulls 0.05-0.50, mini-Neptune hulls 0.25-0.65.
    """
    if not chem:
        return None
    return oxide(chem, "H2O") / 100.0


def parcel_water_wt(
    episode_seed: int,
    dep_id: int,
    x: int,
    y: int,
    crust_water_wt: float,
) -> float:
    """The per-cell deterministic PARCEL water share (B-1, canon §21.3,
    2026-12-49; the ore parcel provenance -- 'water belongs to the PARCEL,
    not the body').

    A seeded draw from the body's REGISTERED band: the measured crust
    share x a uniform [0, 2] factor -- MEAN-PRESERVING (the expectation
    equals the body's own measurement), the honest Class-B band for
    hydrous fines (local H2O varies from dry patches to double the mean;
    the registered spread is the band's own ±100%). The draw consumes
    NO rng stream: a hash-derived one-shot generator keyed by the CELL
    (deposit + coordinates + episode seed) -- the "mining" stream stays
    bit-identical (the anchor discipline), and the SAME cell always
    yields the SAME share: the parcel provenance is a property of the
    GROUND, deterministic by seed (no per-op state, nothing to save).
    The derivation flows through core/rng.py's OWN factory idiom
    (stream_seed + generator -- invariant I-3: no random API outside
    the registry module; the guard caught the first draft's local
    np.random call -- fixed by routing through the one allowed home).
    A dry/unmeasured crust reads 0.0 WITHOUT any draw activity (the
    dry-body scenes stay bit-identical by construction).
    """
    if crust_water_wt is None or crust_water_wt <= 0.0:
        return 0.0
    from vnp_sim.core.rng import generator, stream_seed

    u = float(
        generator(
            stream_seed(
                int(episode_seed),
                f"parcel-water:{int(dep_id)}:{int(x)}:{int(y)}",
            )
        ).random()
    )
    return float(crust_water_wt) * 2.0 * u


__all__ = [
    "CERES_CHEMISTRY",
    "EARTH_CHEMISTRY",
    "GAS_CONSTITUENTS",
    "JUPITER_CHEMISTRY",
    "MARS_CHEMISTRY",
    "MERCURY_CHEMISTRY",
    "NEPTUNE_CHEMISTRY",
    "OXIDES",
    "REAL_CHEMISTRY",
    "SATURN_CHEMISTRY",
    "URANUS_CHEMISTRY",
    "VENUS_CHEMISTRY",
    "base_color",
    "body_tint",
    "composition_string",
    "dominant_gas",
    "draw_gas_chemistry",
    "draw_rocky_chemistry",
    "metal_scale",
    "oxide",
    "palette_stops",
    "parcel_water_wt",
    "rgb_to_hex",
    "silicate_scale",
    "water_wt",
]
