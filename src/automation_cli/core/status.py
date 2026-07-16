"""Job status vocabulary — the five states a job row can hold."""

from typing import Final

PENDING: Final = 'pending'
IN_FLIGHT: Final = 'in_flight'
SUCCEEDED: Final = 'succeeded'
FAILED: Final = 'failed'
AMBIGUOUS: Final = 'ambiguous'
