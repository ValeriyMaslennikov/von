"""Inter-probe electromagnetic communication (TZ-COMMS, night 24).

The REAL physics of a deep-space radio link, with every constant sourced
(docs/TZ-COMMS section 1: the full worked brief lives there; the
subagent N24-R1 research of 2026-12-17 validated the model against the
Voyager 2 downlink -- 160 bps at ~130 AU closes with ~6 dB margin).

Class rules (TZ-PHYSICS-FIDELITY section 2): no "radio range" knob, no
guaranteed delivery, no FTL. A link closes at rate R only when

    Pr - N0 - 10*log10(R) >= EB/N0_req + margin           [dB]

with Pr = EIRP + Gr - FSPL and N0 = k*T_sys. Light delay is d/c in
SIMULATION seconds (1 tick = 60 s); the frame's own airtime (payload
bits / rate) is added on top -- a slow link is honestly slow.

Hardware (Class-A, flown): the Voyager telecom stack -- a 3.66 m HGA,
a 23 W X-band transmitter (NSSDC 1977-076A), aperture efficiency 0.63
(DESCANSO Voyager; the DSN 70 m antennas measure 0.67-0.70, Slobin &
Richter NTRS 19890018534). Receiver T_sys = 300 K is Class-B (no flown
deep-space spacecraft-receiver number is publicly downloadable; the
honest engineering band is 150-500 K -- registered in TZ-COMMS section 4).

The stack is PART OF THE BUS (as on Voyager: 245.9 kg of 729.3 kg =
33.7% of the spacecraft, 39.6% of the power budget, NTRS 19880009400):
no new mass appears, the existing dry_kg already carries it. The 23 W
transmit draw over a <= 1-hour frame is below the burn-power model's
resolution (MW-class burns) -- not modeled, registered as Class-C floor.

Determinism: pure functions, no RNG, no wall clock (I-3/I-5).
"""

from __future__ import annotations

import math

# --- Physical constants (SI-exact where defined so) -----------------------
C_LIGHT = 299_792_458.0  # m/s, exact -- SI definition (BIPM). Class-A.
K_BOLTZ = 1.380649e-23  # J/K, exact -- SI 2019. Class-A.
# The metre was re-fixed via the AU definition (IAU 2012 Res B2):
# AU_M lives in orbits.py; re-imported so every comms formula shares
# the ONE metre of the codebase (no second constants table).
from vnp_sim.core.si import TICK_SECONDS  # noqa: E402
from vnp_sim.universe.orbits import AU_M  # noqa: E402

# --- Flight hardware anchors (docs/TZ-COMMS section 1) --------------------
F_XBAND = 8.4e9  # Hz -- Voyager X-band downlink (NSSDC 1977-076A). Class-A.
APERTURE_ETA = 0.63  # Voyager HGA efficiency (DESCANSO; DSN 0.67-0.70).
DISH_M = 3.66  # m -- Voyager HGA diameter (NSSDC). Class-A.
TX_W = 23.0  # W -- Voyager X-band TWTA (NSSDC). Class-A.
T_SYS_K = 300.0  # K -- spacecraft receiver chain, Class-B (band 150-500).
EBNO_REQ_DB = 3.0  # dB -- CCSDS 131.0-B LDPC era + implementation loss. Class-B.
LINK_MARGIN_DB = 3.0  # dB -- standard design margin (DSN practice). Class-B.
HPBW_K = 70.0  # HPBW ~ 70*lambda/D [deg] -- antenna-theory rule. Class-B.
MIN_RATE_BPS = 1.0  # the honest floor: below 1 bps the link is NOT closed.
# The MODEM's own bandwidth ceiling (Class-A): Voyager's lifetime telemetry
# rates ran 0.01-115.2 kbps (NSSDC 1977-076A) -- the fastest frame the flight
# hardware ever locked. No invented megabit modems: at short range the link
# budget is not the constraint, the RADIO is.
MAX_MODEM_BPS = 115_200.0

# One radio frame = one bounded payload (same budget as a thought record:
# the pilot's channel, not a bulk uplink). UTF-8 bytes, 8 bits each.
MAX_TEXT_CHARS = 200

# EARTH-VERIFY anchor (unit test target): Voyager 2's 160 bps downlink at
# 130 AU through a DSN 70 m station. Reproduced by the model with ~6 dB
# margin -- see tests/test_comms.py.
_DSN_GAIN_DBI = 74.17  # 70 m X-band, Slobin & Richter. Class-A.
_DSN_T_SYS_K = 20.9  # zenith X-band, Slobin & Richter. Class-A.


def gain_dbi(diameter_m: float, freq_hz: float, eta: float = APERTURE_ETA) -> float:
    """Parabolic-dish gain: G = eta * (pi*D/lambda)^2, in dBi.

    Validated: eta=0.685, D=70 m, f=8.42 GHz -> 74.17 dBi -- exactly the
    measured DSS-14 gain (Slobin & Richter, NTRS 19890018534).
    """
    wavelength_m = C_LIGHT / freq_hz
    return 10.0 * math.log10(eta * (math.pi * diameter_m / wavelength_m) ** 2)


def fspl_db(distance_m: float, freq_hz: float) -> float:
    """Free-space path loss: 20*log10(4*pi*d/lambda) [dB] (Friis 1946)."""
    wavelength_m = C_LIGHT / freq_hz
    return 20.0 * math.log10(4.0 * math.pi * distance_m / wavelength_m)


def pr_dbw(p_tx_w: float, g_tx_dbi: float, g_rx_dbi: float,
           distance_m: float, freq_hz: float) -> float:
    """Received power [dBW]: EIRP + Gr - FSPL."""
    eirp = 10.0 * math.log10(max(p_tx_w, 1e-12)) + g_tx_dbi
    return eirp + g_rx_dbi - fspl_db(distance_m, freq_hz)


def n0_dbw_per_hz(t_sys_k: float = T_SYS_K) -> float:
    """Noise density N0 = k*T [dBW/Hz] (Shannon's floor)."""
    return 10.0 * math.log10(K_BOLTZ * max(t_sys_k, 1e-3))


def rate_bps_closed(distance_m: float, p_tx_w: float = TX_W,
                    freq_hz: float = F_XBAND,
                    dish_m: float = DISH_M,
                    t_sys_k: float = T_SYS_K,
                    ebno_req_db: float = EBNO_REQ_DB,
                    margin_db: float = LINK_MARGIN_DB) -> float:
    """The MAXIMUM data rate at which the link CLOSES at this distance.

    R_max = 10^((Pr - N0 - Eb/N0_req - margin)/10), capped by the flight
    modem's bandwidth (MAX_MODEM_BPS, NSSDC). Near-field floor: the
    far-field Friis formula does not apply inside one wavelength -- the
    loss is clamped at the lambda boundary (Class-C, registered). Below
    1 bps the link is honestly dead -- the caller refuses, the sim never
    invents reach.
    """
    wavelength_m = C_LIGHT / freq_hz
    d = max(distance_m, wavelength_m)  # near-field floor (Class-C)
    g = gain_dbi(dish_m, freq_hz)
    pr = pr_dbw(p_tx_w, g, g, d, freq_hz)
    headroom_db = pr - n0_dbw_per_hz(t_sys_k) - ebno_req_db - margin_db
    return min(MAX_MODEM_BPS, 10.0 ** (headroom_db / 10.0))


def light_delay_s(distance_m: float) -> float:
    """One-way light time t = d/c [s]. No exceptions, no FTL."""
    return max(distance_m, 0.0) / C_LIGHT


def light_delay_ticks(distance_m: float) -> int:
    """Light time in simulation ticks (1 tick = 60 s), rounded UP."""
    if distance_m <= 0.0:
        # Same parking orbit: the wave still crosses the (short) range in
        # under a minute -- one tick is the clock's resolution floor.
        return 1
    return max(1, math.ceil(light_delay_s(distance_m) / TICK_SECONDS))


def frame_ticks(text: str, rate_bps: float) -> int:
    """Airtime of ONE frame: utf-8 payload bits / rate [ticks]."""
    bits = len(text.encode("utf-8")) * 8
    return max(1, math.ceil(bits / max(rate_bps, 1e-9) / TICK_SECONDS))


def hpbw_deg(diameter_m: float = DISH_M, freq_hz: float = F_XBAND) -> float:
    """Half-power beamwidth ~ 70*lambda/D [deg] -- how narrow the pencil is."""
    wavelength_m = C_LIGHT / freq_hz
    return HPBW_K * wavelength_m / diameter_m


def pointing_loss_db(error_deg: float, diameter_m: float = DISH_M,
                     freq_hz: float = F_XBAND) -> float:
    """Gaussian main-lobe pointing loss L = 12*(err/HPBW)^2 [dB] (Class-B)."""
    hpbw = hpbw_deg(diameter_m, freq_hz)
    return 12.0 * (error_deg / hpbw) ** 2


def earth_verify_rate_bps(distance_au: float = 130.0) -> float:
    """The sanity anchor: Voyager-2's downlink through a DSN 70 m station.

    23 W / 3.66 m / X-band sender, DSN 70 m (74.17 dBi, 20.9 K) receiver,
    Eb/N0 2.5 dB (Voyager-era concatenated coding) + 2.5 dB misc losses
    (modulation index ~60 deg: 75% of power rides the data subcarrier).
    Returns the CLOSED rate in bps (~690 at 130 AU): the OPERATIONAL
    160 bps rides 10*log10(690/160) ~= 6.4 dB below it -- the honest
    operational margin the brief predicted. The test pins BOTH: the
    closed rate stays within a factor-of-3 band of 690 (the model is
    neither dead nor optimistic beyond Voyager physics) AND the margin
    over the operational 160 bps stays >= 5 dB.
    """
    d_m = distance_au * AU_M
    g_probe = gain_dbi(DISH_M, F_XBAND)
    pr = pr_dbw(TX_W, g_probe, _DSN_GAIN_DBI, d_m, F_XBAND)
    pr_data = pr - 1.25  # residual-carrier modulation index 60 deg
    headroom = pr_data - n0_dbw_per_hz(_DSN_T_SYS_K) - 2.5 - 2.5
    return 10.0 ** (headroom / 10.0)


def distance_m_between(pos_a: tuple[float, float, float],
                       pos_b: tuple[float, float, float]) -> float:
    """Euclidean distance between two AU-cartesian positions, in metres."""
    return math.sqrt(
        sum((a - b) ** 2 for a, b in zip(pos_a, pos_b, strict=True))
    ) * AU_M


def link_report(distance_m: float) -> dict[str, float | int | None]:
    """The honest per-destination link card (for observations/telemetry).

    delay_ticks is the LIGHT delay only; rate_bps is the closed rate at
    the design margin; a dead link reports rate None (the caller refuses).
    """
    rate = rate_bps_closed(distance_m)
    if rate < MIN_RATE_BPS:
        return {
            "distance_au": round(distance_m / AU_M, 4),
            "delay_ticks": light_delay_ticks(distance_m),
            "rate_bps": None,
            "closed": False,
        }
    return {
        "distance_au": round(distance_m / AU_M, 4),
        "delay_ticks": light_delay_ticks(distance_m),
        "rate_bps": float(f"{rate:.3g}"),
        "closed": True,
    }


def hardware_card() -> dict[str, float | int]:
    """The ship's OWN radio stack, as published to the pilot (view facts)."""
    return {
        "dish_m": DISH_M,
        "tx_w": TX_W,
        "freq_ghz": round(F_XBAND / 1e9, 2),
        "gain_dbi": round(gain_dbi(DISH_M, F_XBAND), 2),
        "t_sys_k": T_SYS_K,
        "hpbw_deg": round(hpbw_deg(), 3),
        "max_text_chars": MAX_TEXT_CHARS,
    }


__all__ = [
    "APERTURE_ETA",
    "C_LIGHT",
    "DISH_M",
    "EBNO_REQ_DB",
    "F_XBAND",
    "HPBW_K",
    "K_BOLTZ",
    "LINK_MARGIN_DB",
    "MAX_MODEM_BPS",
    "MAX_TEXT_CHARS",
    "MIN_RATE_BPS",
    "TX_W",
    "T_SYS_K",
    "distance_m_between",
    "earth_verify_rate_bps",
    "frame_ticks",
    "fspl_db",
    "gain_dbi",
    "hardware_card",
    "hpbw_deg",
    "light_delay_s",
    "light_delay_ticks",
    "link_report",
    "n0_dbw_per_hz",
    "pointing_loss_db",
    "pr_dbw",
    "rate_bps_closed",
]
