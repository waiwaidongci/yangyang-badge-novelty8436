from enum import StrEnum


class Role(StrEnum):
    ADMIN = 'admin'
    ANALYST = 'analyst'
    WRITER = 'analyst'
    VIEWER = 'viewer'


class RunStatus(StrEnum):
    QUEUED = 'queued'
    PENDING = 'queued'
    RUNNING = 'running'
    COMPLETED = 'completed'
    SUCCEEDED = 'completed'
    DONE = 'completed'
    FAILED = 'failed'
    ERROR = 'failed'
    INTERRUPTED = 'interrupted'
    PARTIAL = 'partial'
    RESUMABLE = 'resumable'


class Decision(StrEnum):
    APPROVED = 'approved'
    SIGNED = 'approved'
    ACCEPTED = 'approved'
    REJECTED = 'rejected'
    DENIED = 'rejected'


class RangeStatus(StrEnum):
    RESOLVED = 'resolved'
    COMPLETE = 'resolved'
    UNRESOLVED = 'unresolved'
    PENDING = 'unresolved'
    INTERRUPTED = 'interrupted'
    MIXED = 'mixed'


class HandoverStatus(StrEnum):
    DRAFT = 'draft'
    OPEN = 'draft'
    SIGNED = 'signed'
    APPROVED = 'signed'
    POST_SIGN_BASIS = 'post_sign_basis'
