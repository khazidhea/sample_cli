"""The two event vocabularies, kept side by side on purpose.

The ``events`` journal records canonical transitions and is the
stable surface integration tests assert against. The stderr stream
narrates the run for humans and may evolve between versions. Where
both state the same durable fact, the name is deliberately identical.
"""

# Journal (canonical, stable)
JOB_REGISTERED = 'job.registered'
JOB_SUPERSEDED = 'job.superseded'
ATTEMPT_STARTED = 'attempt.started'
ATTEMPT_OK = 'attempt.ok'
ATTEMPT_FAILED = 'attempt.failed'
ATTEMPT_REJECTED = 'attempt.rejected'
ATTEMPT_TIMEOUT = 'attempt.timeout'
ATTEMPT_LOST = 'attempt.lost'
BUDGET_EXHAUSTED = 'budget.exhausted'
RETRY_MATCHED = 'retry.matched'
RECONCILE_LOOKUP = 'reconcile.lookup'
RECONCILE_FOUND = 'reconcile.found'
RECONCILE_NOT_FOUND = 'reconcile.not_found'
RECONCILE_UNAVAILABLE = 'reconcile.unavailable'

# Narration (stderr, may evolve)
NARRATE_BATCH_ACCEPTED = 'batch.accepted'
NARRATE_JOB_ACCEPTED = 'job.accepted'
NARRATE_JOB_SKIPPED = 'job.skipped'
NARRATE_JOB_STATE = 'job.state'
NARRATE_HTTP_REQUEST = 'http.request'
NARRATE_HTTP_RESPONSE = 'http.response'
NARRATE_HTTP_ERROR = 'http.error'
NARRATE_RETRY_BACKOFF = 'retry.backoff'
NARRATE_RATELIMIT_PAUSE = 'ratelimit.pause'
NARRATE_RATELIMIT_ADAPT = 'ratelimit.adapt'
NARRATE_RETRY_MATCHED = RETRY_MATCHED
NARRATE_RECONCILE_ERROR = 'reconcile.error'
NARRATE_JOB_PARKED = 'job.parked'
NARRATE_SHUTDOWN_SIGNAL = 'shutdown.signal'
NARRATE_SHUTDOWN_DRAIN = 'shutdown.drain'
NARRATE_STATE_FLUSH = 'state.flush'
NARRATE_RESUME_PLAN = 'resume.plan'
NARRATE_JOB_CLAIM = 'job.claim'
NARRATE_CLAIM_WATCH = 'claim.watch'

DRAIN_TIMEOUT = 'drain.timeout'
RECOVER_STALE = 'recover.stale'
