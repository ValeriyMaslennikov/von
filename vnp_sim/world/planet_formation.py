"""GEO-8 (TZ PART XX section 58): the CAUSAL planetary chemistry + the
single geological truth gate.

Night 66. The owner's completion spec (docs/TZ-PLANETARY-GEOLOGY.md
PART XX) makes one thing non-negotiable: the planet's chemistry must
FLOW from its system's formation, and ``resource_rich`` must stop being
an arbitrary seeded multiplier. This module is that causal bridge:

* ``star_feh`` -- the host star's metallicity [Fe/H]. Sol is 0.0 BY
  DEFINITION (the solar yardstick); every other star draws from the
  thin-disk spread on its own ``feh:<star_id>`` registry stream
  (Class-C: the local thin disk spans roughly -0.5 .. +0.4 dex -- the
  band is the population spread, NOT a per-star measurement; per-star
  published values are deliberately not invented here).
* ``causal_chemistry`` -- modulates a SEEDED rocky crust by the star's
  metallicity (refractory enrichment ~ 10^(feh/2), clamped to a modest
  band -- a super-solar disk makes iron/titania/alumina richer crusts)
  and by the snow line (volatiles scale with the distance ratio a/snow:
  inside the line the disk bakes the hull dry, beyond it the hull keeps
  its water). MEASURED chemistries (the real bodies' REAL_CHEMISTRY
  tables) are NEVER modulated -- an XRF table is a fact, not a draw.
* ``ore_fertility`` -- the replacement for the legacy ``resource_rich``
  draw U(0.5, 1.5). Physical meaning (documented, Class-C): the
  ACCESSIBLE ORE-FIELD DENSITY at the surface -- what fraction of the
  crust the body's own geology has conveniently cracked, exposed and
  concentrated into minable fields. It grows with the crust's own
  metal/silicate scales (geochem.metal_scale -- already chemistry-
  causal since night 26), with the tectonic reworking that exhumes and
  concentrates ores (plate-active >> episodic >> ancient >> dead), with
  hydrothermal reworking on wet crusts, and with the star's metallicity
  (a metal-rich disk supplies more ore metals). Band [0.10, 1.80],
  deliberately overlapping the legacy U(0.5, 1.5) so the economy the
  legacy band calibrated does not silently break.

THE GATE. ``CAUSAL_GEO`` (env ``VON_CAUSAL_GEO``, the VON_TYPED_MINING
convention) is ONE gate = ONE consistent world:

    VON_CAUSAL_GEO=1 =>
      chemistry modulated causally (seeded worlds only),
      resource_rich = ore_fertility (never the seeded draw),
      the P1-T05 surface grid DERIVED from the typed deposit model
      (deposits.derive_deposits -- no second generator),
      the typed composition books always active (the mined cells are
      typed ground by construction, the CRUST_FRACTION fallback never
      engages on them).

    VON_CAUSAL_GEO=0 (default) => every legacy stream, byte and anchor
      untouched (the whole corpus stays byte-identical; the flip is an
      owner decision per TZ 58.6, evidenced by this module's battery).

Pure functions only; the one gate (VON_CAUSAL_GEO) lives in
vnp_sim.core.gates -- the cross-layer binding the layer contract
requires (engineering reads it too).
"""

from __future__ import annotations

from dataclasses import replace

from vnp_sim.world import geochem

# The VON_CAUSAL_GEO gate lives in vnp_sim.core.gates (the cross-layer
# binding: engineering reads it too and the layer contract forbids that
# import direction). Every reader accesses gates.CAUSAL_GEO LAZILY so
# the tests' monkeypatch pattern keeps working.

# The thin-disk metallicity band (Class-C): the LOCAL thin disk's [Fe/H]
# spread is roughly -0.5 .. +0.4 dex (the solar neighborhood population;
# individual published star values are per-star facts this model does
# not pretend to know). Sol itself is 0.0 by construction.
_FEH_LO, _FEH_HI = -0.5, 0.4

# The refractory enrichment band: 10^(feh/2) over the measured disk
# spread stays inside ~0.7 .. ~1.45 -- a modest, honest modulation (the
# full dex range would be false precision for a Class-C model).
_REFRACTORY_MIN, _REFRACTORY_MAX = 0.70, 1.45

# The volatile (H2O) gradient band vs the snow line: inside the line a
# baked hull keeps ~55% of the drawn share, a far-out hull up to 1.6x.
_VOLATILE_MIN, _VOLATILE_MAX = 0.55, 1.60

# ore_fertility anchors (Class-C engineering band):
#   tectonic reworking exhumes and concentrates ore fields --
#     plate-active   +0.30  (orogenic belts, hydrothermal cells)
#     episodic       +0.10  (stagnant-lid pulses)
#     ancient        -0.05  (a fossil crust, mostly buried)
#     none/unknown   -0.15  (no reworking at all)
_TECTONIC_FERTILITY = {
    "plate-active": 0.30,
    "episodic": 0.10,
    "ancient": -0.05,
    "none": -0.15,
    "": -0.15,
}
# A wet crust reworks its deposits hydrothermally (>= 3 wt% H2O).
_HYDROTHERMAL_WATER_WT = 0.03
_HYDROTHERMAL_BONUS = 0.06
# The metallicity lever: +1 dex [Fe/H] ~ +0.25 fertility.
_FEH_FERTILITY = 0.25
_FERTILITY_MIN, _FERTILITY_MAX = 0.10, 1.80

# The oxides the refractory lever touches (the crust's silicate set,
# geochem.OXIDES order-independent -- handled by name).
_SILICATE_OXIDES = ("SiO2", "TiO2", "Al2O3", "FeO", "MgO", "CaO", "S", "Na2O")
# SiO2 responds at half strength (silicon is the diluent as much as the
# commodity -- refractory enrichment mostly redistributes the rest).
_SIO2_DAMPING = 0.5


def star_feh(rngs, star) -> float:
    """The host star's metallicity [Fe/H] dex (Class-C thin-disk band).

    Deterministic per (registry, star): its own ``feh:<star_id>``
    stream, created lazily like every named stream -- no existing
    stream's draw order is touched (the chem:<star> precedent, night
    26). Sol is 0.0 BY DEFINITION (the solar yardstick itself).
    """
    if star.id == "sol":
        return 0.0
    return round(float(rngs.get(f"feh:{star.id}").uniform(_FEH_LO, _FEH_HI)), 3)


def causal_chemistry(
    feh: float,
    a_au: float,
    snow_line_au: float,
    pairs: tuple[tuple[str, float], ...],
) -> tuple[tuple[str, float], ...]:
    """Modulate a SEEDED crust by the star's metallicity and the snow line.

    The legacy draw (geochem.draw_rocky_chemistry) picks the body's
    band; THIS function adds the formation-era causal layer on top:

    * refractory enrichment: metal-rich disks build metal-rich crusts.
      The silicate oxides scale by 10^(feh/2) (SiO2 half-damped), then
      renormalize to the same 100 wt% dry-rock convention the bands
      use. MEASURED tables never pass through here.
    * the volatile gradient: the H2O hull share scales with the
      distance to the snow line (inside the line the disk bakes the
      hull dry; beyond it the hull keeps its water). Bodies without an
      H2O pair stay dry -- this never invents water.

    Rounding matches the legacy convention (2 dp oxides, 1 dp H2O).
    """
    refractory = _clip(10.0 ** (0.5 * feh), _REFRACTORY_MIN, _REFRACTORY_MAX)
    ratio = a_au / snow_line_au if snow_line_au > 0.0 else 1.0
    volatile = _clip(0.55 + 0.45 * ratio, _VOLATILE_MIN, _VOLATILE_MAX)

    scaled: list[tuple[str, float]] = []
    for name, wt in pairs:
        if name == "H2O":
            scaled.append((name, wt))
            continue
        factor = refractory
        if name == "SiO2":
            factor = 1.0 + (refractory - 1.0) * _SIO2_DAMPING
        scaled.append((name, wt * factor))
    # Renormalize the dry-rock set to 100 wt% (the XRF convention the
    # measured tables already follow).
    dry_total = sum(w for n, w in scaled if n != "H2O")
    out: list[tuple[str, float]] = []
    for name, wt in scaled:
        if name == "H2O":
            out.append(("H2O", round(wt * volatile, 1)))
        else:
            out.append((name, round(wt * (100.0 / dry_total), 2)))
    return tuple(out)


def ore_fertility(
    planet, chemistry: tuple[tuple[str, float], ...], feh: float
) -> float:
    """The ACCESSIBLE ORE-FIELD DENSITY of the surface (Class-C band).

    The physical replacement of the legacy ``resource_rich`` draw
    U(0.5, 1.5). What it claims -- and nothing more -- is the share of
    the crust the body's own geology has cracked, exposed and
    concentrated into minable FIELDS at the surface:

      + the crust's own metal scale (geochem.metal_scale, night 26 --
        a Mars-class crust is iron-rich, a Mercury-class crust is not);
      + the silicate scale at a third of the weight (quartz/feldspar
        feeds the silicate economy);
      + the tectonic reworking term (the exhumation/concentration
        engine);
      + a hydrothermal bonus on wet crusts (water reworks deposits);
      + the star's metallicity (a metal-rich disk supplies ore metals).

    Deliberately NOT modeled (documented gaps, not hidden knobs):
    impact gardening, aqueous sedimentary pre-concentration, crustal
    age (a fertility from the crust's OWN chemistry and dynamics, not
    from an extra free parameter). Band [0.10, 1.80] overlaps the legacy
    [0.5, 1.5] so the calibrated economy does not silently break.
    """
    if not chemistry:
        metal_s = sil_s = 1.0
    else:
        metal_s = geochem.metal_scale(chemistry)
        sil_s = geochem.silicate_scale(chemistry)
    tect = _TECTONIC_FERTILITY.get(planet.tectonics, -0.15)
    water = geochem.water_wt(chemistry) or 0.0
    hydro = _HYDROTHERMAL_BONUS if water >= _HYDROTHERMAL_WATER_WT else 0.0
    fertility = (
        0.55
        + 0.45 * (metal_s - 1.0)
        + 0.15 * (sil_s - 1.0)
        + tect
        + hydro
        + _FEH_FERTILITY * feh
    )
    return round(_clip(fertility, _FERTILITY_MIN, _FERTILITY_MAX), 3)


def apply_causal(
    planet, feh: float, snow_line_au: float, rngs=None, star_id: str = ""
):
    """One planet under the causal gate -> the replaced dataclass.

    Measured bodies (``real=True``) keep their chemistry untouched (an
    XRF table is a fact); their ore-field density still becomes causal
    (the surface accessibility of their own measured crust). Seeded
    bodies get the chemistry modulation AND the causal fertility.
    """
    if planet.real:
        chemistry = planet.chemistry
    else:
        chemistry = causal_chemistry(
            feh, planet.a_au, snow_line_au, planet.chemistry
        )
    rich = ore_fertility(planet, chemistry, feh)
    return replace(planet, chemistry=chemistry, resource_rich=rich)


def _clip(v: float, lo: float, hi: float) -> float:
    return float(min(hi, max(lo, v)))
