"""Deterministic terrain generation for the public v1 terrain specifications."""

from __future__ import annotations

import random
from collections import deque

from src.api import GenerationFailure, Terrain, TerrainGenerationSpec, TerrainTopology


class TerrainGenerator:
    """Generate connected floor geometry using only the supplied seed."""

    def __init__(self) -> None:
        pass

    @staticmethod
    def _neighbors(cell: tuple[int, int], rows: int, columns: int):
        r, c = cell
        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nr, nc = r + dr, c + dc
            if 0 <= nr < rows and 0 <= nc < columns:
                yield nr, nc

    def _grow_tree(self, rows: int, columns: int, count: int, rng: random.Random,
                   require_branch: bool = False) -> set[tuple[int, int]] | None:
        if count == 0:
            return set()
        if rows * columns < count:
            return None
        for _ in range(80):
            start = (rng.randrange(rows), rng.randrange(columns))
            cells = {start}
            while len(cells) < count:
                frontier = []
                for cell in cells:
                    for candidate in self._neighbors(cell, rows, columns):
                        if candidate not in cells:
                            degree = sum(n in cells for n in self._neighbors(candidate, rows, columns))
                            if degree == 1:
                                frontier.append(candidate)
                if not frontier:
                    break
                cells.add(rng.choice(frontier))
            if len(cells) == count:
                branch_count = sum(sum(n in cells for n in self._neighbors(c, rows, columns)) >= 3 for c in cells)
                if not require_branch or branch_count >= 1:
                    return cells
        return None


    def _grow_general(self, rows: int, columns: int, count: int, rng: random.Random):
        if count == 0:
            return set()
        cells = {(rng.randrange(rows), rng.randrange(columns))}
        while len(cells) < count:
            frontier = {neighbor for cell in cells
                        for neighbor in self._neighbors(cell, rows, columns)
                        if neighbor not in cells}
            if not frontier:
                return None
            cells.add(rng.choice(sorted(frontier)))
        return cells

    def _path(self, rows: int, columns: int, count: int, rng: random.Random,
              bent: bool) -> set[tuple[int, int]] | None:
        if count < (3 if bent else 2):
            return None
        if not bent:
            options = []
            if count <= columns:
                options.append((rng.randrange(rows), rng.randrange(rows), 0))
            if count <= rows:
                options.append((rng.randrange(columns), rng.randrange(columns), 1))
            if not options:
                return None
            axis = rng.choice(options)[2]
            if axis == 0:
                r = rng.randrange(rows); c = rng.randrange(columns - count + 1)
                return {(r, x) for x in range(c, c + count)}
            r = rng.randrange(rows - count + 1); c = rng.randrange(columns)
            return {(x, c) for x in range(r, r + count)}
        # One L-shaped simple path; each leg is nonempty.
        candidates = []
        for horizontal_first in (True, False):
            for r in range(rows):
                for c in range(columns):
                    for h in range(1, columns):
                        v = count - 1 - h
                        if v >= 1 and c + h < columns and r + v < rows:
                            cells = {(r, x) for x in range(c, c + h + 1)}
                            cells.update((y, c + h) for y in range(r + 1, r + v + 1))
                            candidates.append(cells)
                    for h in range(1, columns):
                        v = count - 1 - h
                        if v >= 1 and c - h >= 0 and r + v < rows:
                            cells = {(r, x) for x in range(c - h, c + 1)}
                            cells.update((y, c - h) for y in range(r + 1, r + v + 1))
                            candidates.append(cells)
        candidates = [x for x in candidates if len(x) == count]
        return rng.choice(candidates) if candidates else None

    def generate_terrain(self, specification: TerrainGenerationSpec, seed: int) -> Terrain:
        if type(specification) is not TerrainGenerationSpec:
            raise TypeError("specification must be a TerrainGenerationSpec")
        if type(seed) is not int or not 0 <= seed <= 2**31 - 1:
            raise ValueError("seed must be an integer from 0 through 2**31 - 1")
        rng = random.Random(seed)
        rows, columns = specification.rows, specification.columns
        low, high = specification.min_open_tiles, specification.max_open_tiles
        topology = specification.topology
        if high == 0 and topology is TerrainTopology.GENERAL:
            count = 0
        elif low == 0 and topology is TerrainTopology.GENERAL and rng.random() < 0.05:
            count = 0
        else:
            minimum = max(low, 2 if topology is not TerrainTopology.GENERAL else 1)
            if topology is TerrainTopology.STRAIGHT_PATH:
                high = min(high, max(rows, columns))
            elif topology is TerrainTopology.BENT_PATH:
                high = min(high, rows + columns - 1)
            count = rng.randint(minimum, high) if minimum <= high else minimum
        cells = None
        attempts = max(1, specification.max_attempts)
        for _ in range(attempts):
            if topology is TerrainTopology.STRAIGHT_PATH:
                cells = self._path(rows, columns, count, rng, False)
            elif topology is TerrainTopology.BENT_PATH:
                cells = self._path(rows, columns, count, rng, True)
            elif topology is TerrainTopology.BRANCHING_TREE:
                cells = self._grow_tree(rows, columns, count, rng, True)
            else:
                cells = self._grow_general(rows, columns, count, rng)
            if cells is not None:
                break
        if cells is None:
            raise GenerationFailure("TerrainGenerator", "could not create the requested connected topology within the attempt budget")
        grid = [list("#" * columns) for _ in range(rows)]
        for r, c in cells:
            grid[r][c] = "."
        return Terrain(tuple("".join(line) for line in grid))
