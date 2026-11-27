from sqlalchemy import JSON, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from src.config.database import Base


class Review(Base):
    __tablename__ = 'reviews'

    run_id: Mapped[int] = mapped_column(ForeignKey('analysis_runs.id'), primary_key=True)
    reviewer_id: Mapped[int] = mapped_column(ForeignKey('accounts.id'))
    decision: Mapped[str] = mapped_column(String(16))
    note: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(32))
    # Immutable signed handover bytes/snapshot.  Post-sign judgments are stored
    # on range_findings/range_basis and never merged back into this object.
    snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    handover_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    signed_disposition: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    post_sign_basis: Mapped[list | None] = mapped_column(JSON, nullable=True)
