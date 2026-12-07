"""Assemble complete deterministic levels using the injected terrain provider."""

from __future__ import annotations

import random
from collections import deque

from src.api import (
    ArtifactDefinition, CharacterDefinition, EnemyDefinition, GenerationFailure,
    LevelDefinition, Position, Terrain, TerrainTopology,
)


class LevelGenerator:
    """Build levels without replacing or bypassing the supplied terrain generator."""

    def __init__(self, terrain_generator) -> None:
        if terrain_generator is None or not callable(getattr(terrain_generator, "generate_terrain", None)):
            raise TypeError("terrain_generator must provide generate_terrain")
        self._terrain_generator = terrain_generator

    @staticmethod
    def _graph(terrain):
        cells = {(r, c) for r, row in enumerate(terrain.terrain_rows)
                 for c, value in enumerate(row) if value == "."}
        graph = {cell: tuple((cell[0] + dr, cell[1] + dc)
                             for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1))
                             if (cell[0] + dr, cell[1] + dc) in cells)
                 for cell in cells}
        return graph

    @staticmethod
    def _distances(graph, start):
        distances = {start: 0}
        queue = deque([start])
        while queue:
            here = queue.popleft()
            for nxt in graph[here]:
                if nxt not in distances:
                    distances[nxt] = distances[here] + 1
                    queue.append(nxt)
        return distances

    @staticmethod
    def _has_alternate(graph, start, goal):
        # An alternate route exists iff at least one edge on a chosen route can
        # be removed while the endpoints remain connected.
        parent = {start: None}
        queue = deque([start])
        while queue and goal not in parent:
            here = queue.popleft()
            for nxt in graph[here]:
                if nxt not in parent:
                    parent[nxt] = here
                    queue.append(nxt)
        if goal not in parent:
            return False
        path = []
        node = goal
        while parent[node] is not None:
            path.append((parent[node], node))
            node = parent[node]
        for a, b in path:
            seen = {start}
            queue = deque([start])
            while queue:
                here = queue.popleft()
                for nxt in graph[here]:
                    if (here == a and nxt == b) or (here == b and nxt == a):
                        continue
                    if nxt not in seen:
                        seen.add(nxt); queue.append(nxt)
            if goal in seen:
                return True
        return False

    def generate_level(self, specification, seed: int) -> LevelDefinition:
        if type(seed) is not int or not 0 <= seed <= 2**31 - 1:
            raise ValueError("seed must be an integer from 0 through 2**31 - 1")
        rng = random.Random(seed)
        terrain_spec = specification.terrain_spec
        for attempt in range(specification.max_attempts):
            terrain_seed = (seed + attempt) % (2**31)
            try:
                terrain = self._terrain_generator.generate_terrain(terrain_spec, terrain_seed)
            except Exception:
                if attempt + 1 == specification.max_attempts:
                    raise
                continue
            if type(terrain) is not Terrain:
                continue
            graph = self._graph(terrain)
            cells = sorted(graph)
            if len(cells) < 2:
                continue
            degrees = {cell: len(neighbors) for cell, neighbors in graph.items()}
            branches = sum(degree >= 3 for degree in degrees.values())
            dead_ends = sum(degree == 1 for degree in degrees.values())
            if branches < specification.min_branch_tiles or dead_ends > specification.max_dead_end_tiles:
                continue
            if terrain_spec.topology is TerrainTopology.BRANCHING_TREE and dead_ends < 3:
                continue
            if terrain_spec.topology in (TerrainTopology.STRAIGHT_PATH, TerrainTopology.BENT_PATH):
                endpoints = [cell for cell in cells if degrees[cell] == 1]
            else:
                endpoints = cells
            pairs = []
            for start in endpoints:
                distances = self._distances(graph, start)
                for goal in endpoints:
                    if goal <= start or goal not in distances:
                        continue
                    distance = distances[goal]
                    if specification.min_route_moves <= distance <= specification.max_route_moves:
                        if specification.require_alternate_path and not self._has_alternate(graph, start, goal):
                            continue
                        pairs.append((distance, start, goal))
            if not pairs:
                continue
            # Prefer longer legal routes, then use the seed for deterministic tie-breaking.
            best_distance = max(item[0] for item in pairs)
            best = [item for item in pairs if item[0] == best_distance]
            _, start, goal = rng.choice(best)

            occupied = {start, goal}
            placements = [cell for cell in cells if cell not in occupied]
            if specification.allow_entities_on_endpoints:
                placements = cells[:]
            needed = specification.artifact_count + specification.enemy_count
            if not specification.allow_entity_overlap and len(placements) < needed:
                continue
            if specification.allow_entity_overlap and needed and not placements:
                continue
            rng.shuffle(placements)
            if specification.enemy_count and not specification.allow_entities_on_endpoints:
                placements = [cell for cell in placements if cell != start]
            elif specification.enemy_count and specification.allow_entities_on_endpoints:
                enemy_placements = [cell for cell in placements if cell != start]
                if len(enemy_placements) < specification.enemy_count and not specification.allow_entity_overlap:
                    continue
            if specification.allow_entity_overlap:
                chosen = [rng.choice(placements) for _ in range(specification.artifact_count)]
                enemy_placements = [cell for cell in placements if cell != start]
                if specification.enemy_count and not enemy_placements:
                    continue
                chosen.extend(rng.choice(enemy_placements) for _ in range(specification.enemy_count))
            else:
                artifact_pool = placements
                chosen_artifacts = artifact_pool[:specification.artifact_count]
                used = set(chosen_artifacts)
                enemy_pool = [cell for cell in placements if cell not in used and cell != start]
                if len(enemy_pool) < specification.enemy_count:
                    continue
                chosen = chosen_artifacts + enemy_pool[:specification.enemy_count]
            artifact_cells = chosen[:specification.artifact_count]
            enemy_cells = chosen[specification.artifact_count:]
            artifacts = tuple(
                ArtifactDefinition(f"artifact-{i}", Position(*cell),
                                   rng.randint(specification.artifact_value_min, specification.artifact_value_max))
                for i, cell in enumerate(artifact_cells)
            )
            enemies = tuple(
                EnemyDefinition(f"enemy-{i}", Position(*cell),
                                rng.randint(specification.enemy_penalty_min, specification.enemy_penalty_max))
                for i, cell in enumerate(enemy_cells)
            )
            return LevelDefinition(
                level_id=specification.level_id,
                profile_id=specification.profile_id,
                seed=seed,
                terrain=terrain,
                start=Position(*start),
                exit=Position(*goal),
                character=CharacterDefinition(specification.agent_id),
                artifacts=artifacts,
                enemies=enemies,
                patrols=(),
            )
        raise GenerationFailure("LevelGenerator", "no valid level was produced within the attempt budget")
