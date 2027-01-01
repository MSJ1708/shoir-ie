"""R2-35. A payback is a number only when rounding cannot change it.

Found in review: with flows hundreds of millions of times the investment the slack for rounding in the sums is larger
than a real shortfall, so a shortfall of 1e-4 on an investment of 100 was reported as paid back in year 3. Such a case now
gives no payback and a reason. Ordinary figures, and figures that are large but nowhere near a balance of zero, are
decided as before.

Working for the main case. -100, then +X, then -X, then 99.9999: the balances are -100, X - 100, -100, -0.0001. The
investment is short by 0.0001. The slack is 4 x 2**-52 x (100 + 2X + 99.9999), about 1.5e-4 for X = 8.43e10, which is
larger than the shortfall, so the old code called the investment repaid.
"""
import math

import pytest

from shoir_app_calculations import discounted_payback, discounted_payback_result, investment_measures
from shoir_target_engines import PAYBACK_PRECISION_NOTE, analyze_engineering_economics

HUGE = 84319429026.67
TRAP = [-100, HUGE, -HUGE, 99.9999]


def simple(flows):
    return analyze_engineering_economics(flows, 0, currency="SAR")


def test_a_shortfall_hidden_by_huge_flows_gives_no_payback_and_says_why():
    result = simple(TRAP)
    assert result["simple_payback_periods"] is None
    assert result["payback_status"] == "PRECISION_LIMIT"
    assert result["payback_note"] == PAYBACK_PRECISION_NOTE


def test_the_discounted_payback_also_gives_none_for_the_same_figures():
    assert discounted_payback(TRAP, 0) is None
    assert discounted_payback_result(TRAP, 0)[1] == "PRECISION_LIMIT"


def test_the_investment_screen_shows_the_reason_and_not_a_number():
    rows = [{"year": y, "cash_flow": v} for y, v in enumerate(TRAP)]
    measures = investment_measures(rows, 0)
    assert measures["discounted_payback_years"] is None
    assert measures["payback_note"] == PAYBACK_PRECISION_NOTE


def test_flows_too_large_for_a_float_give_none_and_not_an_exception():
    flows = [-1e308, 1e308, 1e308]
    assert discounted_payback(flows, 0) is None
    assert discounted_payback_result(flows, 50)[1] == "PRECISION_LIMIT"
    far = discounted_payback([-1.0, 1e308 / 10, 1.0], 5000)
    assert far is None or isinstance(far, float)  # no exception is the point


def test_ordinary_and_large_but_clear_cases_are_decided_as_before():
    assert simple([-100, 50, 50])["simple_payback_periods"] == pytest.approx(2.0)
    assert simple([-100, 50, 50])["payback_status"] == "CALCULATED"
    assert simple([-100, 50, 1e11])["simple_payback_periods"] == pytest.approx(1 + 50 / 1e11)
    assert simple([-100, 20, 30])["payback_status"] == "NOT_PAID_BACK"
    assert simple([100, 20])["payback_status"] == "NO_INVESTMENT"
    assert discounted_payback([-100, 60, 60, 1e12], 0) == pytest.approx(1 + 40 / 60)
    assert discounted_payback_result([-100, 60, 30], 0) == (None, "NOT_PAID_BACK")


def test_a_real_shortfall_that_rounding_cannot_hide_is_still_not_paid_back():
    for short in ([-103256581.16, 11733744.13, 79555521.98, 11967315.04], [-1000, 999.99999999]):
        assert simple(short)["payback_status"] == "NOT_PAID_BACK"
        assert discounted_payback_result(short, 0)[1] == "NOT_PAID_BACK"


def test_the_guard_never_turns_a_clean_answer_into_a_wrong_one():
    """Random clear cases: wherever the guard stays quiet the answer equals the exact fraction arithmetic answer."""
    import random
    from fractions import Fraction

    rng = random.Random(35)
    quiet = 0
    for _ in range(400):
        n = rng.randint(2, 8)
        flows = [-rng.randint(1, 10_000)] + [rng.randint(-3000, 6000) for _ in range(n)]
        got = simple(flows)
        if got["payback_status"] == "PRECISION_LIMIT":
            continue
        quiet += 1
        balance, expected = Fraction(0), None
        exact = [Fraction(f) for f in flows]
        running = []
        for f in exact:
            balance += f
            running.append(balance)
        if running[-1] >= 0:
            for i in range(len(exact) - 1, 0, -1):
                if running[i - 1] < 0 <= running[i]:
                    expected = (i - 1) + min(Fraction(1), -running[i - 1] / exact[i])
                    break
        if expected is None:
            assert got["simple_payback_periods"] is None
        else:
            assert got["simple_payback_periods"] == pytest.approx(float(expected), rel=1e-12)
    assert quiet == 400, "integer figures of this size must never trip the guard"
