import pytest

from app.domain.errors import Conflict, InvalidBuilding
from app.domain.floor import Floor
from app.domain.models import Adjacency, Door, Neighbor, Room

A, B, C = Room(1, "A", "OFFICE"), Room(2, "B", "HALLWAY"), Room(3, "C", "KITCHEN")


def _floor(
    *,
    name: str = "L1",
    level: int = 0,
    rooms: list[Room] | None = None,
    neighbors: list[tuple[int, int]] | None = None,
    doors: list[Door] | None = None,
) -> Floor:
    return Floor(
        name=name,
        level=level,
        rooms=[A, B, C] if rooms is None else rooms,
        neighbors=[] if neighbors is None else neighbors,
        doors=[] if doors is None else doors,
    )


class TestValueObjects:
    def test_room_trims_and_rejects_blank_or_non_positive(self):
        assert Room(1, "  A ", " OFFICE ") == Room(1, "A", "OFFICE")
        with pytest.raises(InvalidBuilding, match="name and category"):
            Room(1, " ", "OFFICE")
        with pytest.raises(InvalidBuilding, match="room id must be positive"):
            Room(0, "A", "OFFICE")

    def test_door_kind_follows_its_rooms(self):
        assert Door(1, frozenset({1})).is_external is True
        assert Door(1, frozenset({1, 2})).is_external is False

    @pytest.mark.parametrize("rooms", [frozenset(), frozenset({1, 2, 3})])
    def test_door_needs_one_or_two_rooms(self, rooms):
        with pytest.raises(InvalidBuilding, match="one or two rooms"):
            Door(1, rooms)

    def test_door_rejects_non_positive_ids(self):
        with pytest.raises(InvalidBuilding, match="door id must be positive"):
            Door(0, frozenset({1}))
        with pytest.raises(InvalidBuilding, match="door room id must be positive"):
            Door(1, frozenset({0, 1}))


class TestFloorInvariants:
    def test_a_neighbor_pair_is_stored_once_and_seen_from_both_rooms(self):
        floor = _floor(neighbors=[(1, 2)], doors=[Door(10, frozenset({1, 2}))])
        assert floor.neighbors_of(1) == [Neighbor(2, 10)]
        assert floor.neighbors_of(2) == [Neighbor(1, 10)]
        assert floor.adjacencies() == [Adjacency(1, 2, 10)]

    def test_neighbors_without_a_door(self):
        floor = _floor(neighbors=[(2, 1), (1, 3)])
        assert floor.neighbors_of(1) == [Neighbor(2, None), Neighbor(3, None)]
        assert floor.adjacencies() == [Adjacency(1, 2, None), Adjacency(1, 3, None)]

    def test_rejects_blank_name_and_duplicate_rooms(self):
        with pytest.raises(InvalidBuilding, match="floor name is required"):
            _floor(name=" ")
        with pytest.raises(InvalidBuilding, match="room 1 is duplicated"):
            _floor(rooms=[A, A])

    def test_rejects_self_neighbor_and_unknown_room(self):
        with pytest.raises(InvalidBuilding, match="adjacent to itself"):
            _floor(neighbors=[(1, 1)])
        with pytest.raises(InvalidBuilding, match="room 9 is not on this floor"):
            _floor(neighbors=[(1, 9)])

    def test_internal_door_must_sit_on_a_neighbor_pair(self):
        with pytest.raises(InvalidBuilding, match="not neighbors"):
            _floor(doors=[Door(10, frozenset({1, 2}))])

    def test_one_internal_door_per_pair(self):
        with pytest.raises(InvalidBuilding, match="already have a door"):
            _floor(
                neighbors=[(1, 2)],
                doors=[Door(10, frozenset({1, 2})), Door(11, frozenset({1, 2}))],
            )

    def test_external_door_needs_a_room_on_the_floor(self):
        with pytest.raises(InvalidBuilding, match="not on this floor"):
            _floor(doors=[Door(20, frozenset({9}))])

    def test_external_door_is_never_a_neighbor_door(self):
        floor = _floor(neighbors=[(1, 2)], doors=[Door(20, frozenset({1}))])
        assert floor.neighbors_of(1) == [Neighbor(2, None)]

    def test_rooms_and_doors_are_read_only_views(self):
        floor = _floor()
        with pytest.raises(TypeError):
            floor.rooms[9] = A


class TestAddInternalDoor:
    def test_creates_the_neighbor_pair_when_missing(self):
        floor = _floor()
        adjacency = floor.add_internal_door(Door(10, frozenset({2, 1})))
        assert adjacency == Adjacency(1, 2, 10)
        assert floor.neighbors_of(1) == [Neighbor(2, 10)]
        assert 10 in floor.doors

    def test_fills_the_door_of_existing_neighbors(self):
        floor = _floor(neighbors=[(1, 2)])
        assert floor.add_internal_door(Door(10, frozenset({1, 2}))).door_id == 10
        assert floor.adjacencies() == [Adjacency(1, 2, 10)]

    def test_second_door_on_a_pair_conflicts_and_changes_nothing(self):
        floor = _floor(neighbors=[(1, 2)], doors=[Door(10, frozenset({1, 2}))])
        with pytest.raises(Conflict, match="already have a door"):
            floor.add_internal_door(Door(11, frozenset({1, 2})))
        assert 11 not in floor.doors

    def test_duplicate_door_id_conflicts_without_linking_rooms(self):
        floor = _floor(doors=[Door(20, frozenset({1}))])
        with pytest.raises(Conflict, match="already exists"):
            floor.add_internal_door(Door(20, frozenset({2, 3})))
        assert floor.neighbors_of(2) == []

    def test_rejects_an_external_door(self):
        with pytest.raises(InvalidBuilding):
            _floor().add_internal_door(Door(20, frozenset({1})))
