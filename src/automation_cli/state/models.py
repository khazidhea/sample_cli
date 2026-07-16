from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

SCHEMA_VERSION = 1
STATUSES = ('pending', 'in_flight', 'succeeded', 'failed', 'ambiguous')


class Base(DeclarativeBase):
    """Declarative base for the state file's four tables."""


class Job(Base):
    __tablename__ = 'jobs'
    __table_args__ = (
        Index(
            'ux_jobs_live_hash',
            'hash',
            unique=True,
            sqlite_where=text('superseded_by IS NULL'),
        ),
        CheckConstraint(
            "status IN ('pending', 'in_flight', 'succeeded', 'failed', "
            "'ambiguous')",
            name='ck_jobs_status',
        ),
    )

    op_id: Mapped[str] = mapped_column(primary_key=True)
    hash: Mapped[str]
    name: Mapped[str] = mapped_column(index=True)
    payload: Mapped[str]
    key: Mapped[str] = mapped_column(unique=True)
    status: Mapped[str] = mapped_column(index=True)
    attempts: Mapped[int] = mapped_column(default=0)
    instance_id: Mapped[str | None] = mapped_column(default=None)
    reason: Mapped[str | None] = mapped_column(default=None)
    reconciled: Mapped[bool] = mapped_column(default=False)
    replayed: Mapped[bool] = mapped_column(default=False)
    superseded_by: Mapped[str | None] = mapped_column(
        ForeignKey('jobs.op_id'),
        default=None,
    )
    claimed_by_run: Mapped[str | None] = mapped_column(
        ForeignKey('runs.run_id'),
        default=None,
    )
    claim_epoch: Mapped[int] = mapped_column(default=0)
    updated_at: Mapped[str]


class Event(Base):
    __tablename__ = 'events'

    event_id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        autoincrement=True,
    )
    run_id: Mapped[str] = mapped_column(ForeignKey('runs.run_id'))
    op_id: Mapped[str | None] = mapped_column(
        ForeignKey('jobs.op_id'),
        default=None,
        index=True,
    )
    ts: Mapped[str]
    event: Mapped[str]
    from_status: Mapped[str | None] = mapped_column(default=None)
    to_status: Mapped[str | None] = mapped_column(default=None)
    detail: Mapped[str | None] = mapped_column(default=None)


class Run(Base):
    __tablename__ = 'runs'

    run_id: Mapped[str] = mapped_column(primary_key=True)
    started_at: Mapped[str]
    finished_at: Mapped[str | None] = mapped_column(default=None)
    argv: Mapped[str]
    pid: Mapped[int]
    pid_start: Mapped[str | None] = mapped_column(default=None)
    heartbeat_at: Mapped[str]
    exit_code: Mapped[int | None] = mapped_column(default=None)


class Meta(Base):
    __tablename__ = 'meta'
    __table_args__ = (
        CheckConstraint('id = 1', name='ck_meta_single_row'),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    schema_version: Mapped[int]
    endpoint: Mapped[str]
    created_at: Mapped[str]
