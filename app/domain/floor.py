from collections.abc import Iterable, Mapping
from types import MappingProxyType

from app.domain.errors import Conflict, InvalidBuilding
from app.domain.limits import MAX_LEVEL, MAX_NAME_LENGTH, MIN_LEVEL
from app.domain.models import Adjacency, Door, Neighbor, Room


class Floor:
    """The rooms, neighbor pairs, and doors of one floor.

    A neighbor pair is stored once, as an undirected edge. A door is an attribute of
    that edge, so "room A and room B disagree about their door" cannot be represented.
    All invariants are checked when the floor is built and kept by `add_internal_door`.
    """

    def __init__(
        self,
        *,
        name: str,
        level: int,
        rooms: Iterable[Room],
        neighbors: Iterable[tuple[int, int]] = (),
        doors: Iterable[Door] = (),
    ) -> None:
        cleaned = name.strip()
        if not cleaned:
            raise InvalidBuilding("floor name is required")
        if len(cleaned) > MAX_NAME_LENGTH:
            raise InvalidBuilding(f"floor name must be at most {MAX_NAME_LENGTH} characters")
        if not MIN_LEVEL <= level <= MAX_LEVEL:
            raise InvalidBuilding(f"level must be between {MIN_LEVEL} and {MAX_LEVEL}")
        self._name = cleaned
        self._level = level
        self._rooms: dict[int, Room] = {}
        for room in rooms:
            if room.id in self._rooms:
                raise InvalidBuilding(f"room {room.id} is duplicated")
            self._rooms[room.id] = room
        self._adjacent: dict[int, set[int]] = {room_id: set() for room_id in self._rooms}
        self._doors: dict[int, Door] = {}
        self._door_by_pair: dict[frozenset[int], int] = {}
        for room_a, room_b in neighbors:
            self._connect(room_a, room_b)
        for door in doors:
            self._attach(door)

    @property
    def name(self) -> str:
        return self._name

    @property
    def level(self) -> int:
        return self._level

    @property
    def rooms(self) -> Mapping[int, Room]:
        return MappingProxyType(self._rooms)

    @property
    def doors(self) -> Mapping[int, Door]:
        return MappingProxyType(self._doors)

    def has_room(self, room_id: int) -> bool:
        return room_id in self._rooms

    def neighbors_of(self, room_id: int) -> list[Neighbor]:
        return [
            Neighbor(room_id=other, door_id=self._door_by_pair.get(frozenset((room_id, other))))
            for other in sorted(self._adjacent.get(room_id, ()))
        ]

    def adjacencies(self) -> list[Adjacency]:
        """Each neighbor pair once, lower room id first."""
        return [
            Adjacency(
                room_id=low,
                neighbour_id=high,
                door_id=self._door_by_pair.get(frozenset((low, high))),
            )
            for low in sorted(self._adjacent)
            for high in sorted(self._adjacent[low])
            if low < high
        ]

    def add_internal_door(self, door: Door) -> Adjacency:
        """Put a door between two rooms, making them neighbors if they are not yet."""
        if door.is_external:
            raise InvalidBuilding(f"door {door.id} must connect two rooms")
        if door.id in self._doors:
            raise Conflict(f"door {door.id} already exists")
        if door.connects_rooms in self._door_by_pair:
            raise Conflict("these rooms already have a door")
        low, high = sorted(door.connects_rooms)
        self._connect(low, high)
        self._attach(door)
        return Adjacency(room_id=low, neighbour_id=high, door_id=door.id)

    def _connect(self, room_a: int, room_b: int) -> None:
        if room_a == room_b:
            raise InvalidBuilding(f"room {room_a} cannot be adjacent to itself")
        for room_id in (room_a, room_b):
            if room_id not in self._rooms:
                raise InvalidBuilding(f"room {room_id} is not on this floor")
        self._adjacent[room_a].add(room_b)
        self._adjacent[room_b].add(room_a)

    def _attach(self, door: Door) -> None:
        if door.id in self._doors:
            raise InvalidBuilding(f"door {door.id} is duplicated")
        for room_id in door.connects_rooms:
            if room_id not in self._rooms:
                raise InvalidBuilding(
                    f"door {door.id} connects room {room_id}, which is not on this floor"
                )
        if not door.is_external:
            low, high = sorted(door.connects_rooms)
            if high not in self._adjacent[low]:
                raise InvalidBuilding(
                    f"door {door.id} connects rooms {low} and {high}, which are not neighbors"
                )
            if door.connects_rooms in self._door_by_pair:
                raise InvalidBuilding(f"rooms {low} and {high} already have a door")
            self._door_by_pair[door.connects_rooms] = door.id
        self._doors[door.id] = door
