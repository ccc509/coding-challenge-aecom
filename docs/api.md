# API

The generated reference is at `/docs` (Swagger UI) and `/openapi.json` on a running server. Each route there lists the statuses it can return, with the body shape and, for `503`, the `Retry-After` header, and the create and replace routes carry an example for each body shape. This page explains the rules behind it.


`GET /health` runs `SELECT 1`. It returns `{"status": "ok"}`, or `503` when the database does not answer. It does not require a token.

Building and door routes require `Authorization: Bearer <token>`. `POST /api/token` does not.

| Method   | Path                                 | Behavior                                                                                                                          |
| -------- | ------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------- |
| `POST`   | `/api/token`                         | Body `{ "username", "password" }`. Returns `access_token`, `token_type: "bearer"`, and `expires_in` (900 seconds).                |
| `GET`    | `/api/buildings?limit=50&cursor=`    | Active buildings only: `id`, `name`, `version`, `floor_count`, `created_at`, and `next_cursor`. The cursor is `(created_at, id)`. |
| `GET`    | `/api/buildings/{building_id}`       | The full tree, including an archived building                                                                                     |
| `POST`   | `/api/buildings`                     | Creates a building from `name` and `floors`, in the API shape or the fixture shape. `201` with a new UUID and `version: 1`        |
| `PUT`    | `/api/buildings/{building_id}`       | Replaces the tree, in either shape. The UUID stays. The body includes the `version` last read. Omitted rooms and doors are removed |
| `PATCH`  | `/api/buildings/{building_id}`       | Body `{ "name", "version" }`. Renames the building and bumps `version`. The tree is not touched                                   |
| `DELETE` | `/api/buildings/{building_id}`       | Sets `archived_at`. The row stays, so a later GET by id still finds it. Requires `version`                                        |
| `POST`   | `/api/buildings/{building_id}/doors` | Body `{ "id", "room_ids", "version" }`. The client supplies the integer door id. `201` returns the door and the new version       |

Field names follow the fixture: `floor_name`, `adjacent_rooms`, `connects_rooms`, `is_external`, `category`. Create and replace take either of two body shapes. The shape is chosen from the data: a floor whose `rooms` is an object means the fixture shape.

| | API shape (responses use it) | Fixture shape (`building_data(1).json`) |
| --- | --- | --- |
| `rooms`, `doors` | lists | objects keyed by id. A key must equal the id inside |
| Room `adjacent_rooms` | `[{ "room_id", "door_id" }]` | `[6, 7]`. The door is the internal door between the two rooms |
| Room `doors` | not present | optional. When present it must match the floor's doors that touch the room |
| Ids | integers | integers, or digit strings such as `"51076"` |

Both shapes are turned into the same drafts and go through the same checks, so a bad request fails with `422` against the shape that was sent. The seed reads the file through the fixture model, so the seed and `POST /api/buildings` are one path. Responses always use the API shape.

`PUT` is the update verb because the body is the whole tree. `PATCH` changes the name alone, so a rename does not resend the tree. Archive is a soft delete: the assignment asks to archive a building, and the list hides archived rows.

The door route sits under the building because room `17` can exist in more than one building. Both rooms must be on the same floor. The new door is internal. External doors arrive through the fixture or a full-tree write. Adding a door also records the neighbor link when it is missing, and fills the door id when the neighbor link is already there with an empty value.

| Situation                                                                                | Status |
| ---------------------------------------------------------------------------------------- | ------ |
| Unknown building or room                                                                 | `404`  |
| Archived building, stale `version`, duplicate door id, or a second door on the same pair | `409`  |
| Broken tree, duplicate floor name, rooms on different floors, or the same room twice     | `422`  |
| A value over the limits below, such as a room id of 3 billion or a 300-character name    | `422`  |
| Request body over `MAX_BODY_BYTES` (10 MB)                                               | `413`  |
| Building lock not granted within `LOCK_TIMEOUT` (2s), a statement over `STATEMENT_TIMEOUT` (10s), or no free connection within `DB_POOL_TIMEOUT` (5s) | `503` with `Retry-After: 1` |
| Wrong username or password on `POST /api/token`                                          | `401`  |
| Missing, expired, or altered bearer token                                                | `401`  |

## Limits

The domain, the request schemas, and the database columns share one set of limits (`app/domain/limits.py`), so an oversized value is a `422` and never a database error.

| Value | Limit |
| --- | --- |
| Room, door, and neighbor ids | 1 to 2,147,483,647 (32-bit, as in the database) |
| `level` | 32-bit integer |
| `version` | 1 to 9,223,372,036,854,775,807 (bigint) |
| Building, floor, and room names | 200 characters, after trimming |
| Room category | 100 characters, after trimming |
| Floors per building | 1,000 |
| Rooms per floor | 50,000 |
| Doors per floor | 100,000 |
| Neighbors per room | 1,000 |
| Request body | `MAX_BODY_BYTES`, 10 MB. A declared length is rejected before the body is read, and a chunked body is stopped as it is read |

A retry of the same door, same id and same two rooms, returns `200` with that door and the current version. That covers a client whose first success response was lost. The same door id with a different pair stays `409`.
