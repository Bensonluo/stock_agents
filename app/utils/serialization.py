"""Conversion of analysis results to native Python types.

The analysis tools compute with numpy and pandas, so their results carry numpy
scalars, arrays and floats that are not finite. Those values reach the API
responses, the database and the report tool, and every JSON writer on the way
handles them differently (``np.float64`` subclasses ``float`` and is written as
a number, ``np.int64`` does not and needs a fallback). This module is the one
place that turns them into values ``json.dumps`` accepts without a fallback.
"""

from __future__ import annotations

from typing import Any

import numpy as np


def to_serializable(obj: Any) -> Any:
    """Convert numpy types and other non-serializable objects to native Python types.

    A float that is not finite becomes ``None``; a tuple stays a tuple; any
    other object is returned as it came.

    Args:
        obj: Object to convert

    Returns:
        Serializable version of the object
    """
    if isinstance(obj, dict):
        return {k: to_serializable(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [to_serializable(v) for v in obj]
    elif isinstance(obj, tuple):
        return tuple(to_serializable(v) for v in obj)
    elif isinstance(obj, np.integer | np.int64 | np.int32):
        return int(obj)
    elif isinstance(obj, np.floating):
        value = float(obj)
        # Convert NaN and Infinity to None
        if not np.isfinite(value):
            return None
        return value
    elif isinstance(obj, float):
        # Also handle Python floats for NaN/Infinity
        if not np.isfinite(obj):
            return None
        return obj
    elif isinstance(obj, np.ndarray):
        return to_serializable(obj.tolist())
    elif isinstance(obj, np.bool_ | bool):
        return bool(obj)
    else:
        return obj
