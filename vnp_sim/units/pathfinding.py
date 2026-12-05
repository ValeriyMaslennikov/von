"""Grid pathfinding over terrain (PLAN.md P2-T03; spec 9.2 — routes are world-side).

networkx A* on the passable-tile graph; edge weight = RELATIVE terrain
movement cost (MOVE_DELAY_TICKS). The world turns the chosen tile into a
calendar delay from its physical size and the rover's real speed
(terrain.move_delay_ticks); the graph only decides WHICH tiles to cross,
not how many minutes that takes. The WORLD computes routes for MoveTo
proposals; brains never pathfind themselves — they only propose destinations.

The grid is a sphere [x=lon, y=lat]: the graph wraps across the antimeridian
(x) and is clamped at the poles (y).
"""

from __future__ import annotations

import networkx as nx

from vnp_sim.world.terrain import MIN_MOVE_DELAY, MOVE_DELAY_TICKS, passable_mask


def build_graph(terrain) -> nx.Graph:
    """4-neighbor graph over passable tiles, weights = relative move cost."""
    width, height = terrain.shape
    passable = passable_mask(terrain)
    graph = nx.Graph()
    graph.graph["width"] = width  # wrap distance for the A* heuristic
    for x in range(width):
        for y in range(height):
            if passable[x, y]:
                graph.add_node((x, y))
    for x in range(width):
        for y in range(height):
            if not passable[x, y]:
                continue
            # East neighbor wraps; the north/south neighbor clamps at the poles.
            for nx_, ny_ in (((x + 1) % width, y), (x, y + 1)):
                if 0 <= ny_ < height and passable[nx_, ny_]:
                    graph.add_edge(
                        (x, y),
                        (nx_, ny_),
                        weight=MOVE_DELAY_TICKS[terrain[nx_, ny_]],
                    )
    return graph


def find_path(graph: nx.Graph, start: tuple[int, int], goal: tuple[int, int]):
    """A* route or None if unreachable (heuristic: wrap-aware manhattan)."""

    width = int(graph.graph.get("width", 1))

    def heuristic(a: tuple[int, int], b: tuple[int, int]) -> float:
        dx = abs(a[0] - b[0])
        # The antimeridian is a wrap, not a wall: take the shorter way around.
        dx = min(dx, width - dx)
        return (dx + abs(a[1] - b[1])) * MIN_MOVE_DELAY

    try:
        return nx.astar_path(graph, start, goal, heuristic=heuristic, weight="weight")
    except (nx.NodeNotFound, nx.NetworkXNoPath):
        return None
