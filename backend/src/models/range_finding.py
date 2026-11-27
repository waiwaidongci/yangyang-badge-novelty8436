from sqlalchemy import JSON, Boolean, Float, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.config.database import Base


class RangeFinding(Base):
    """Persisted verdict/checkpoint for one old-bench reading range."""

    __tablename__ = 'range_findings'
    __table_args__ = (UniqueConstraint('run_id', 'part_id', name='uq_range_findings_run_part'),)

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey('analysis_runs.id'), index=True)
    part_id: Mapped[str] = mapped_column(String(40), index=True)
    clip_variant: Mapped[str | None] = mapped_column(String(40), nullable=True)
    status: Mapped[str] = mapped_column(String(20), index=True, default='unresolved')
    verdict: Mapped[str | None] = mapped_column(String(24), index=True, nullable=True)
    action: Mapped[str] = mapped_column(String(16), index=True, default='manual')
    section: Mapped[str | None] = mapped_column(String(32), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    score_lower: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_upper: Mapped[float | None] = mapped_column(Float, nullable=True)
    threshold: Mapped[float | None] = mapped_column(Float, nullable=True)
    item: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    investigation: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    checkpoint: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    settled_at: Mapped[str | None] = mapped_column(String(32), nullable=True)
    signed_at: Mapped[str | None] = mapped_column(String(32), nullable=True)
    included_in_signed_order: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    basis_only: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    post_sign: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[str] = mapped_column(String(32))
    updated_at: Mapped[str] = mapped_column(String(32))


# Oracle-friendly singular/checkpoint names.
RangeCheckpoint = RangeFinding
RangeCheck = RangeFinding
ReadingRange = RangeFinding
RangeResult = RangeFinding
