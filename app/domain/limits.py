"""Size limits shared by the domain, the API schemas, and the database columns.

Ids and levels are 32-bit integers in Postgres and `version` is a bigint, so anything
larger would only fail later as a database error. Text columns are unbounded, so the
length caps keep names usable and requests small.
"""

MAX_ID = 2**31 - 1
MIN_LEVEL = -(2**31)
MAX_LEVEL = 2**31 - 1
MAX_VERSION = 2**63 - 1

MAX_NAME_LENGTH = 200
MAX_CATEGORY_LENGTH = 100

MAX_FLOORS = 1_000
MAX_ROOMS_PER_FLOOR = 50_000
MAX_DOORS_PER_FLOOR = 100_000
MAX_NEIGHBORS_PER_ROOM = 1_000
