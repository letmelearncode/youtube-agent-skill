"""motion2d.lib.fmt: on-screen number formatting (pure Python, runs in the pipeline venv)."""
import pytest

from motion2d.lib import fmt as F


def test_inr_in_crore_and_the_auto_lakh_crore():
    assert F.inr(4200) == "₹4,200 crore"
    assert F.inr(4200, short=True) == "₹4,200 cr"
    assert F.inr(120000) == "₹1.2 lakh crore"
    assert F.inr(120000, auto=False) == "₹120,000 crore"
    assert F.inr(18, unit=None) == "₹18"
    assert F.inr(-350) == "-₹350 crore"
    with pytest.raises(ValueError):
        F.inr(1, unit="billion")


def test_indian_grouping():
    assert F.group_in(1234567) == "12,34,567"
    assert F.group_in(999) == "999"
    assert F.group_in(100000) == "1,00,000"
    assert F.inr_grouped(420000000) == "₹42,00,00,000"
    assert F.group_in(-1234567.5, 1) == "-12,34,567.5"


def test_usd_pct_times_compact():
    assert F.usd(4.2, "billion") == "$4.2 billion"
    assert F.usd(4.2, "billion", short=True) == "$4.2B"
    assert F.pct(250, sign=True) == "+250%"
    assert F.pct(-3.5) == "-3.5%"
    assert F.times(3.4) == "3.4x"
    assert F.compact(4200) == "4.2K" and F.compact(2_000_000) == "2M" and F.compact(950) == "950"


def test_a_counter_keeps_the_final_shape_while_counting():
    f = F.counter(F.inr, 4200, short=True)
    assert f(0) == "₹0 cr" and f(1234.567) == "₹1,235 cr" and f(4200) == "₹4,200 cr"
    g = F.counter(F.inr, 120000)            # lands in lakh crore, so it counts in lakh crore
    assert g(60000) == "₹0.6 lakh crore" and g(120000) == "₹1.2 lakh crore"
    h = F.counter(F.pct, 12.5)
    assert h(3.333) == "3.3%" and h(12.5) == "12.5%"
    assert F.counter(F.usd, 4.25, unit="billion")(1) == "$1.00 billion"


def test_nice_max_is_a_round_axis_top():
    assert F.nice_max(4200) == 5000
    assert F.nice_max(1900) == 2000
    assert F.nice_max(18) == 20
    assert F.nice_max(240) == 250
    assert F.nice_max(0) == 1.0
