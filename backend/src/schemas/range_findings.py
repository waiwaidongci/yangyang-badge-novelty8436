from pydantic import BaseModel, ConfigDict, Field


class RangeJudgmentCreate(BaseModel):
    model_config = ConfigDict(extra='allow', str_strip_whitespace=True)
    part_id: str = Field(min_length=1, max_length=40)
    verdict: str | None = None
    status: str | None = None
    action: str | None = None
    section: str | None = None
    checkpoint: dict | None = None
    item: dict | None = None


class RangeResumeRequest(BaseModel):
    model_config = ConfigDict(extra='allow')
    part_id: str | None = None
    part_ids: list[str] | None = None
    only_unresolved: bool = True
    max_boxes: int | None = Field(default=None, ge=0)
    max_depth: int | None = Field(default=None, ge=1)
    crash_after: int | None = Field(default=None, ge=1)


class RangeFindingInfo(BaseModel):
    model_config = ConfigDict(extra='allow')
    id: int
    run_id: int
    part_id: str
    status: str
    action: str
    verdict: str | None = None
    section: str | None = None
    basis_only: bool = False
    included_in_signed_order: bool = False


RangeCheckCreate = RangeJudgmentCreate
RangeCheckpointInfo = RangeFindingInfo

__all__ = ['RangeJudgmentCreate', 'RangeResumeRequest', 'RangeFindingInfo',
           'RangeCheckCreate', 'RangeCheckpointInfo']
