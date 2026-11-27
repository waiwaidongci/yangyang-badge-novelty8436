from pydantic import BaseModel, ConfigDict, Field

from src.schemas.reviews import ReviewCreate, ReviewInfo


class HandoverCreate(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    run_id: int = Field(gt=0)
    note: str | None = Field(default=None, min_length=4, max_length=1000)


class HandoverSign(ReviewCreate):
    pass


class HandoverInfo(BaseModel):
    model_config = ConfigDict(extra='allow')
    id: int | None = None
    run_id: int
    signed: bool = False
    status: str | None = None
    signed_at: str | None = None
    sections: dict = Field(default_factory=dict)
    rows: list[dict] = Field(default_factory=list)
    physical_disposition: dict = Field(default_factory=dict)
    post_sign_basis: list[dict] = Field(default_factory=list)


HandoverSheet = HandoverInfo
ShiftHandover = HandoverInfo

__all__ = ['HandoverCreate', 'HandoverSign', 'HandoverInfo', 'HandoverSheet',
           'ShiftHandover', 'ReviewCreate', 'ReviewInfo']
