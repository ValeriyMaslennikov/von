"""Grid pathfinding over terrain (PLAN.md P2-T03; spec 9.2 — routes are world-side).

networkx A* on the passable-tile graph; edge weight = move delay of the entered
tile (terrain -> movement cost). The WORLD computes routes for MoveTo proposals;
brains never pathfind themselves — they only propose destinations.
"""

from __future__ import annotations

import networkx as nx

from vnp_sim.world.terrain import MIN_MOVE_DELAY, MOVE_DELAY_TICKS, passable_mask


def build_graph(terrain) -> nx.Graph:
    """4-neighbor graph over passable tiles, weights = MOVE_DELAY_TICKS."""
    size = terrain.shape[0]
    passable = passable_mask(terrain)
    graph = nx.Graph()
    for x in range(size):
        for y in range(size):
            if passable[x, y]:
                graph.add_node((x, y))
    for x in range(size):
        for y in range(size):
            if not passable[x, y]:
                continue
            for nx_, ny_ in ((x + 1, y), (x, y + 1)):
                if 0 <= nx_ < size and 0 <= ny_ < size and passable[nx_, ny_]:
                    graph.add_edge(
                        (x, y),
                        (nx_, ny_),
                        weight=MOVE_DELAY_TICKS[terrain[nx_, ny_]],
                    )
    return graph


def find_path(graph: nx.Graph, start: tuple[int, int], goal: tuple[int, int]):
    """A* route or None if unreachable (heuristic: manhattan * min delay)."""

    def heuristic(a: tuple[int, int], b: tuple[int, int]) -> float:
        return (abs(a[0] - b[0]) + abs(a[1] - b[1])) * MIN_MOVE_DELAY

    try:
        return nx.astar_path(graph, start, goal, heuristic=heuristic, weight="weight")
    except (nx.NodeNotFound, nx.NetworkXNoPath):
        return None
