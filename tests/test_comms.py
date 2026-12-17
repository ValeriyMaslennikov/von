"""N24 (TZ-COMMS): the inter-probe radio under test.

Layers of honesty:
- unit physics: gain/FSPL/rate closures against the sourced anchors
  (Voyager HGA 48.2 dBi, DSN 70 m 74.17 dBi, the 160 bps operational
  downlink of Voyager 2 today);
- the sim integration: light-delay delivery in BOTH time modes, one-shot
  inbox, honest refusals (link_too_long incl. the interstellar wall,
  antenna_busy, target_in_transit), dead-receiver MESSAGE_LOST, pickle
  migration of pre-N24 states;
- the firewall: the rule pilots never transmit, the sim never answers.
"""

from __future__ import annotations

import math
import pickle

import pytest

from vnp_sim.universe import sim as simmod
from vnp_sim.universe.catalog import AU_PER_LY
from vnp_sim.universe.comms import (
    AU_M,
    DISH_M,
    F_XBAND,
    MAX_MODEM_BPS,
    MIN_RATE_BPS,
    earth_verify_rate_bps,
    frame_ticks,
    gain_dbi,
    light_delay_s,
    light_delay_ticks,
    link_report,
    rate_bps_closed,
)
from vnp_sim.universe.sim import SimState

# ---------------- unit physics: the sourced anchors ----------------


def test_voyager_hga_gain() -> None:
    """3.66 m at 8.4 GHz with eta 0.63: ~48.2 dBi (NSSDC/DESCANSO)."""
    g = gain_dbi(DISH_M, F_XBAND)
    assert 47.9 <= g <= 48.5


def test_dsn_seventy_metre_gain() -> None:
    """70 m at 8.42 GHz with eta 0.685: the measured 74.17 dBi (Slobin)."""
    g = gain_dbi(70.0, 8.42e9, eta=0.685)
    assert abs(g - 74.17) < 0.05


def test_earth_verify_reproduces_voyager_two_today() -> None:
    """The model must neither kill nor flatter the real 160 bps link.

    Closed rate at 130 AU with the DSN receiver sits in a factor-of-3 band
    around ~690 bps, and the OPERATIONAL 160 bps keeps >= 5 dB of margin
    (the brief's honest headline).
    """
    closed = earth_verify_rate_bps(130.0)
    assert 300.0 <= closed <= 1200.0
    margin_db = 10.0 * math.log10(closed / 160.0)
    assert margin_db >= 5.0


def test_in_system_link_envelope() -> None:
    """1 AU closes kbps; ~44 AU closes bps; 1 bps dies past ~60 AU."""
    r1au = rate_bps_closed(1.0 * AU_M)
    r44 = rate_bps_closed(44.0 * AU_M)
    assert 1.0e3 <= r1au <= 1.0e4  # kbps class (the brief: ~2.1 kbps)
    assert 0.5 <= r44 <= 5.0  # bps class at the bare threshold
    # 66 AU (past the honest 1 bps wall with margin) must be DEAD:
    assert rate_bps_closed(66.0 * AU_M) < MIN_RATE_BPS


def test_modem_ceiling_not_a_megabit_radio() -> None:
    """Short range is the MODEM's limit (115.2 kbps, NSSDC), not Shannon's."""
    assert rate_bps_closed(1e6) == MAX_MODEM_BPS
    assert rate_bps_closed(1.0) == MAX_MODEM_BPS  # near-field floor: no crash


def test_light_delay_golden_values() -> None:
    """t = d/c: 1 AU = 499.005 s; 1 ly = 1 Julian year (IAU convention)."""
    assert abs(light_delay_s(1.0 * AU_M) - 499.005) < 0.01
    assert abs(light_delay_s(1.0 * AU_M * AU_PER_LY) - 31_557_600.0) < 60.0
    assert light_delay_ticks(0.0) == 1  # same orbit: the clock's floor
    assert light_delay_ticks(1.0 * AU_M) == math.ceil(499.005 / 60)


def test_frame_airtime_grows_on_slow_links() -> None:
    """A 200-char frame at 1 bps takes its honest minutes; at the cap, one tick."""
    text = "д" * 200  # utf-8: 2 bytes per char = 400 bytes = 3200 bits
    assert frame_ticks(text, MAX_MODEM_BPS) == 1
    assert frame_ticks(text, 1.0) == math.ceil(3200.0 / 60)


def test_link_report_refuses_dead_links() -> None:
    """The report is honest: a dead link says closed=False, rate=None."""
    dead = link_report(100.0 * AU_M)
    assert dead["closed"] is False and dead["rate_bps"] is None
    alive = link_report(1.0 * AU_M)
    assert alive["closed"] is True and alive["rate_bps"] > 1000.0


# ---------------- sim integration ----------------


def _two_ship_sim() -> SimState:
    """A minimal fleet: two pilot ships at two Sol planets."""
    sim = SimState.create(seed=42)
    planets = sim.planets_by_star["sol"]
    a, b = planets[0], planets[1]
    sim.spawn_ship("P-1", "sol", a.id, is_bot=False)
    sim.spawn_ship("P-2", "sol", b.id, is_bot=False)
    return sim


def _events(sim: SimState, kind: str) -> list[dict]:
    return [e for e in sim.drain_events() if e.get("event") == kind]


def test_transmit_and_light_delay_delivery() -> None:
    sim = _two_ship_sim()
    ships = list(sim.ships.values())
    near, far = ships[0], ships[1]
    sim.transmit_message(near.id, far.id, "зонд-2, слушай меня")
    sent = _events(sim, "MESSAGE_SENT")
    assert len(sent) == 1
    # the frame is in flight exactly until its arrival tick (slow path)
    assert sim.inbound and sim.inbound[0]["to"] == far.id
    arrive = sim.inbound[0]["arrive_tick"]
    assert arrive > sim.tick  # light delay is REAL, never instant
    sim.step(arrive - sim.tick)
    assert not sim.inbound
    # one-shot inbox: delivered in the next observation, then drained
    obs = sim._bot_observation(far)
    assert obs["inbox"][0]["text"] == "зонд-2, слушай меня"
    assert obs["inbox"][0]["from"] == near.id
    obs2 = sim._bot_observation(far)
    assert "inbox" not in obs2  # read once -- the last_result pattern


def test_transmit_refusals_are_honest() -> None:
    sim = _two_ship_sim()
    near, far = sim.ships["P-1"], sim.ships["P-2"]
    sim.transmit_message(near.id, "ghost", "x")
    assert near.last_result == "no_such_ship"
    sim.transmit_message(near.id, near.id, "x")
    assert near.last_result == "self_address"
    sim.transmit_message(near.id, far.id, "x" * 201)
    assert near.last_result == "text_too_long"
    sim.transmit_message(near.id, far.id, "   ")
    assert near.last_result == "text_empty"
    # every refusal left NOTHING in flight
    assert not sim.inbound


def test_interstellar_p2p_is_physically_dead() -> None:
    """The honest wall: no Voyager-class probe-to-probe link across stars."""
    sim = SimState.create(seed=42)
    sol = sim.planets_by_star["sol"][0]
    # the nearest seeded exo system: alpha-cen
    acen = sim.planets_by_star["alpha-cen"][0]
    sim.spawn_ship("P-1", "sol", sol.id, is_bot=False)
    sim.spawn_ship("P-2", "alpha-cen", acen.id, is_bot=False)
    sim.transmit_message("P-1", "P-2", "alpha centauri, приём")
    assert sim.ships["P-1"].last_result == "link_too_long"
    refused = _events(sim, "MESSAGE_REFUSED")
    assert refused and refused[0]["reason"] == "link_too_long"
    assert refused[0]["distance_au"] > 200_000.0  # 4.37 ly in AU
    assert not sim.inbound


def test_transit_is_a_pointing_limit_not_a_new_state() -> None:
    sim = _two_ship_sim()
    near, far = sim.ships["P-1"], sim.ships["P-2"]
    # put the target in TRANSIT: the honest hop setup on this seed genome
    # refuses for fuel (its own physics test owns that path), so the gate
    # is exercised the way travel_to_planet itself sets the fields --
    # this is a unit test of the TRANSMIT gate, not of travel.
    far.state = "TRANSIT"
    far.depart_planet_id = far.planet_id
    far.planet_id = ""
    far.target_planet_id = near.planet_id
    far.depart_tick = sim.tick
    far.arrival_tick = sim.tick + 10_000
    assert far.state == "TRANSIT"
    sim.transmit_message(near.id, far.id, "ты в полёте?")
    assert near.last_result == "target_in_transit"
    # and the ship in transit cannot point its OWN dish either
    sim.transmit_message(far.id, near.id, "приём")
    assert far.last_result == "antenna_busy"


def test_dead_receiver_frame_is_lost_not_silent() -> None:
    sim = _two_ship_sim()
    near, far = sim.ships["P-1"], sim.ships["P-2"]
    sim.transmit_message(near.id, far.id, "последнее слово")
    arrive = sim.inbound[0]["arrive_tick"]
    # the receiver dies before the wave arrives (fleet mortality removes it)
    del sim.ships[far.id]
    sim.step(arrive - sim.tick)
    lost = _events(sim, "MESSAGE_LOST")
    assert len(lost) == 1 and lost[0]["from"] == near.id


def test_warp_delivery_lands_on_loop_boundaries() -> None:
    """In warp the frame lands at the first loop tick >= arrive_tick."""
    sim = _two_ship_sim()
    near, far = sim.ships["P-1"], sim.ships["P-2"]
    sim.transmit_message(near.id, far.id, "через варп")
    arrive = sim.inbound[0]["arrive_tick"]
    assert arrive > sim.tick
    sim.step(max(simmod.WARP_FAST_THRESHOLD + 1, (arrive - sim.tick) + 10))
    assert not sim.inbound
    obs = sim._bot_observation(far)
    assert obs["inbox"][0]["text"] == "через варп"
    # the event carries the TRUE arrival tick, not the loop's tick
    inbound_ev = _events(sim, "MESSAGE_INBOUND")[0]
    assert inbound_ev["arrive_tick"] == arrive


def test_observation_publishes_the_radio_block() -> None:
    sim = _two_ship_sim()
    near = sim.ships["P-1"]
    obs = sim._bot_observation(near)
    hw = obs["comms"]["hardware"]
    assert hw["dish_m"] == pytest.approx(3.66)
    assert hw["tx_w"] == pytest.approx(23.0)
    assert hw["gain_dbi"] == pytest.approx(48.16, abs=0.1)
    peers = obs["comms"]["peers"]
    assert len(peers) == 1 and peers[0]["ship_id"] == "P-2"
    assert peers[0]["closed"] is True and peers[0]["rate_bps"] > 0


def test_pre_n24_pickle_resumes_lazily() -> None:
    """A pre-N24 state (no inbox/inbound attrs) resumes without invention."""
    sim = _two_ship_sim()
    # strip the N24 attributes: the pre-slice pickle shape
    del sim.__dict__["inbound"]
    for s in sim.ships.values():
        del s.__dict__["inbox"]
    blob = pickle.dumps(sim)
    sim2 = pickle.loads(blob)
    assert not isinstance(getattr(sim2, "inbound", None), list)
    near, far = sim2.ships["P-1"], sim2.ships["P-2"]
    sim2.transmit_message(near.id, far.id, "легаси, приём")
    assert isinstance(sim2.inbound, list) and sim2.inbound
    arrive = sim2.inbound[0]["arrive_tick"]
    sim2.step(arrive - sim2.tick)
    obs = sim2._bot_observation(far)
    assert obs["inbox"][0]["text"] == "легаси, приём"


def test_transmit_in_the_action_vocabulary() -> None:
    from vnp_sim.ai.protocol import ACTION_TYPES, parse_envelope

    assert "transmit" in ACTION_TYPES
    env = {
        "protocol": 1,
        "ship_id": "P-1",
        "thoughts": [{"kind": "plan", "text": "зову соседа"}],
        "action": {"type": "transmit", "to_ship": "P-2", "text": "приём"},
    }
    parsed = parse_envelope(env, ship_id="P-1")
    assert parsed["action"]["to_ship"] == "P-2"


def test_dispatch_carries_transmit_through_one_execution_path() -> None:
    sim = _two_ship_sim()
    sim.dispatch_bot_action("P-1", {
        "type": "transmit", "to_ship": "P-2", "text": "по контракту"})
    assert _events(sim, "MESSAGE_SENT")
    # unknown peers still refuse honestly through the SAME path
    sim.dispatch_bot_action("P-1", {
        "type": "transmit", "to_ship": "nobody", "text": "x"})
    assert sim.ships["P-1"].last_result == "no_such_ship"


def test_rule_pilots_never_transmit() -> None:
    """Firewall: hours of rule-bot polling leave the airwaves empty."""
    from vnp_sim.universe.bots import load_bot_class

    sim = SimState.create(seed=42)
    Bot = load_bot_class()
    for _ in range(3):
        sim.spawn_bot_ship(Bot)
    sim.step(60 * 24 * 30)  # a month of hourly decisions
    assert not sim._inbound_queue()
    for s in sim.ships.values():
        assert not getattr(s, "inbox", [])
