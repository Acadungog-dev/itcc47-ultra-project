"""A cautious shortest-route controller for immutable public world snapshots."""

from __future__ import annotations

from collections import deque

from src.api import WorldAction, WorldActionType


class AgentController:
    """Choose a legal action that advances the explorer toward the exit."""

    def __init__(self) -> None:
        pass

    @staticmethod
    def _neighbors(position):
        r, c = position
        return (
            ((r - 1, c), WorldActionType.MOVE_NORTH),
            ((r + 1, c), WorldActionType.MOVE_SOUTH),
            ((r, c - 1), WorldActionType.MOVE_WEST),
            ((r, c + 1), WorldActionType.MOVE_EAST),
        )

    def choose_action(self, state, agent_id: str) -> WorldAction:
        if agent_id != state.agent_id:
            return WorldAction.wait()
        current = (state.agent_position.row, state.agent_position.column)
        goal = (state.exit_position.row, state.exit_position.column)
        allowed = set(state.allowed_actions)
        if current == goal and WorldActionType.EXIT in allowed:
            return WorldAction(WorldActionType.EXIT)
        
        collected = set(state.collected_artifact_ids)
        for artifact in state.level.artifacts:
            if (artifact.artifact_id not in collected
                    and (artifact.position.row, artifact.position.column) == current
                    and WorldActionType.COLLECT in allowed):
                return WorldAction(WorldActionType.COLLECT, target_id=artifact.artifact_id)

        defeated = set(state.defeated_enemy_ids)
        patrol_ids = {patrol.enemy_id for patrol in state.level.patrols}
        static_enemies = {
            (enemy.position.row, enemy.position.column): enemy.enemy_id
            for enemy in state.level.enemies
            if enemy.enemy_id not in defeated and enemy.enemy_id not in patrol_ids
        }
        blocked = set()
        for observation in state.enemy_observations:
            if observation.enemy_id in patrol_ids and observation.position is not None:
                blocked.add((observation.position.row, observation.position.column))
        blocked.discard(current)

        queue = deque([current])
        first_action = {current: None}
        while queue:
            here = queue.popleft()
            if here == goal:
                break
            for nxt, action in self._neighbors(here):
                if nxt in first_action or nxt in blocked:
                    continue
                position = type(state.agent_position)(nxt[0], nxt[1])
                if state.is_traversable(position):
                    first_action[nxt] = action if here == current else first_action[here]
                    queue.append(nxt)
        if goal in first_action and first_action[goal] in allowed:
            next_action = first_action[goal]
            dr, dc = {
                WorldActionType.MOVE_NORTH: (-1, 0),
                WorldActionType.MOVE_SOUTH: (1, 0),
                WorldActionType.MOVE_WEST: (0, -1),
                WorldActionType.MOVE_EAST: (0, 1),
            }[next_action]
            next_tile = (current[0] + dr, current[1] + dc)
            if next_tile in static_enemies and WorldActionType.ENGAGE in allowed:
                return WorldAction(WorldActionType.ENGAGE, target_id=static_enemies[next_tile])
            return WorldAction(next_action)

        for enemy_position, enemy_id in static_enemies.items():
            if abs(enemy_position[0] - current[0]) + abs(enemy_position[1] - current[1]) == 1:
                if WorldActionType.ENGAGE in allowed:
                    return WorldAction(WorldActionType.ENGAGE, target_id=enemy_id)
        return WorldAction.wait()
