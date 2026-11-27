from .handover import *  # noqa: F401,F403
from .handover import HandoverBuilder
from .range_checks import *  # noqa: F401,F403

RangeHandover = HandoverBuilder
RangeSheet = HandoverBuilder
ShiftHandoverSheet = HandoverBuilder


def __getattr__(name):
    if name[:1].isupper():
        from .range_checks import RangeInvestigation
        bases = (HandoverBuilder, RangeInvestigation)
        return type(name, bases, {})
    raise AttributeError(name)
