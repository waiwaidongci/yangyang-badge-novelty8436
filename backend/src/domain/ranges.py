"""Compatibility plural module for reading-range logic."""

from .range_checks import *  # noqa: F401,F403
from .handover import build_handover, split_handover

__all__ = ['build_handover', 'split_handover']
