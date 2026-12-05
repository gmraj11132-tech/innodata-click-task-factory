# Task: Numeric Step & Origin Granularity Validation for `IntRange` and `FloatRange`

## Problem Statement
Extend Click's numeric range types (`IntRange` and `FloatRange`, backed by `_NumberRangeBase`) to enforce discrete step increments relative to a configurable origin, with floating-point precision handling and step-aware clamping.

## Requirements
1. **Range Construction (`IntRange`, `FloatRange`, `_NumberRangeBase`)**:
   - Accept optional keyword parameters `step: int | float | None = None` and `step_origin: int | float | None = None`.
   - Raise `ValueError` if `step` is provided and is not a finite strictly positive number (`step <= 0`, `NaN`, `inf`, or `bool`), or if `step_origin` is non-finite or `bool`.
   - When `step_origin` is `None`, the effective origin defaults to `min` if `min is not None`, otherwise `0`.

2. **Validation, Floating-Point Tolerance & Stepped Clamping (`convert`)**:
   - When `step is None`, behavior must remain identical to baseline Click.
   - When `step is not None`:
     - Within bounds, converted values must satisfy `(value - effective_origin) == k * step` for an integer `k`.
     - `IntRange` uses exact integer arithmetic; `FloatRange` must account for IEEE-754 floating-point representation noise (e.g., `0.3` with `min=0.0, step=0.1` must be accepted, while `0.35` must fail with `BadParameter`).
     - When `clamp=True` and an input falls outside `[min, max]` (or open bounds), clamp into the valid bounds **and** snap to the nearest valid stepped value inside the range bounds (failing with `BadParameter` if no valid stepped value exists within the range).
   - `_describe_range()` leaves its string format unchanged when `step is None`, and appends `, step={self.step}` when `step is not None` (also handling unbounded ranges where both `min` and `max` are `None` with `step` set).
   - `to_info_dict()` keeps existing keys unchanged when `step is None`, and includes `"step"` and `"step_origin"` when `step is not None`.

## Constraints
- Do not introduce top-level imports prohibited by Click's lightweight import test (`tests/test_imports.py`).
- Preserve 100% compatibility with all existing Click `IntRange`, `FloatRange`, and `to_info_dict()` tests.
- Implement and verify using Python and `pytest` inside `/app`.
