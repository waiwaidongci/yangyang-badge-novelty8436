from sqlalchemy import JSON, Boolean, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from src.config.database import Base


class HandoverOrder(Base):
    """Signed shift handover and its immutable physical disposition."""

    __tablename__ = 'handover_orders'

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey('analysis_runs.id'), unique=True, index=True)
    review_id: Mapped[int | None] = mapped_column(ForeignKey('reviews.run_id'), nullable=True)
    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey('accounts.id'), nullable=True)
    decision: Mapped[str] = mapped_column(String(16), default='approved')
    status: Mapped[str] = mapped_column(String(24), default='signed', index=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    signed_at: Mapped[str] = mapped_column(String(32), index=True)
    snapshot: Mapped[dict] = mapped_column(JSON)
    physical_disposition: Mapped[dict] = mapped_column(JSON)
    post_sign_basis: Mapped[list | None] = mapped_column(JSON, nullable=True)
    immutable: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[str] = mapped_column(String(32))
    updated_at: Mapped[str] = mapped_column(String(32))


Handover = HandoverOrder
HandoverSheet = HandoverOrder
SignedOrder = HandoverOrder
