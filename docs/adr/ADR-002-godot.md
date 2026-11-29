# ADR-002: Godot 4 as the 3D client

- **Status:** accepted 2026-11-29 (owner delegated the engine choice to the
  assistant — PLAN.md §2 decision 7)
- **References:** PLAN.md §2 decisions 7–9, §4.9, §7 Phase 7; survey §3

## Context

The client is a **pure viewer + human-approval surface**: watch a run, inspect
a unit, approve critical operations, scrub replays. Zero simulation logic in
the client (invariant I-8); the sim is headless Python and must run fully in
batch mode without any client. Owner hardware: CPU-only, ≤4 GB VRAM.

## Decision

- **Godot 4** (GDScript), pinned to **4.7.2-stable** (bump to 4.8 when stable);
  MIT license; runs on any GPU/iGPU.
- Transport: WebSocket (`WebSocketPeer`) against the FastAPI sim-gateway
  (P7-T01); protocol schemas are generated from pydantic (single source of
  truth), every snapshot carries a protocol version field.
- Scenes (P7-T02…T05): surface grid, unit primitives with state banners, camera
  pan/zoom, HUD panels (energy/wear/current thought/$ ticker), event log feed,
  modal approval dialogs, replay scrubber. No physics engine use; no AI.

## Consequences

- The sim core has zero Godot/WS coupling; the gateway is optional and off in
  batch mode (invariant I-6).
- Client crashes on protocol drift are contained by schema generation from
  pydantic + the protocol version field.
- Rejected alternatives: Unity/Unreal (heavy, proprietary, wrong fit for a
  viewer), web-based three.js (would require a second protocol surface).
