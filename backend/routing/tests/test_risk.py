import pytest

from routing.services import risk
from routing.services.risk import HIGH, LOW, MODERATE, NO_TRAVEL, SEVERE, assess


@pytest.mark.parametrize(
    "mph,level",
    [
        (0, LOW),
        (24.9, LOW),
        (25, MODERATE),
        (34.9, MODERATE),
        (35, HIGH),
        (44.9, HIGH),
        (45, SEVERE),
        (54.9, SEVERE),
        (55, NO_TRAVEL),
        (80, NO_TRAVEL),
    ],
)
def test_wind_bands(mph, level):
    assert risk.wind_level(mph) == level


@pytest.mark.parametrize(
    "inch,level",
    [
        (0, LOW),
        (0.09, LOW),
        (0.10, MODERATE),
        (0.24, MODERATE),
        (0.25, HIGH),
        (0.49, HIGH),
        (0.50, SEVERE),
        (1.00, SEVERE),
        (1.01, NO_TRAVEL),
    ],
)
def test_rain_bands(inch, level):
    assert risk.rain_level(inch) == level


@pytest.mark.parametrize(
    "inch,level",
    [
        (0, LOW),
        (0.49, LOW),
        (0.5, MODERATE),
        (0.99, MODERATE),
        (1.0, HIGH),
        (1.99, HIGH),
        (2.0, SEVERE),
        (3.0, SEVERE),
        (3.01, NO_TRAVEL),
    ],
)
def test_snow_bands(inch, level):
    assert risk.snow_level(inch) == level


def test_55_mph_is_no_travel_for_any_load():
    assert assess(55, 0, 0, 0).level == NO_TRAVEL
    assert assess(55, 0, 0, 80_000).level == NO_TRAVEL


def test_45_54_mph_heavy_load_is_no_travel():
    assert assess(50, 0, 0, 30_000).level == SEVERE  # not over 30,000
    a = assess(50, 0, 0, 30_001)
    assert a.level == NO_TRAVEL and a.load_rule and a.driver == "wind"


def test_35_44_mph_very_heavy_load_is_severe():
    assert assess(40, 0, 0, 40_000).level == HIGH
    assert assess(40, 0, 0, 40_001).level == SEVERE
    assert assess(34, 0, 0, 79_000).level == MODERATE  # below 35 mph no load rule


def test_worst_condition_wins_and_driver():
    a = assess(10, 0.3, 1.5, 10_000)
    assert a.level == HIGH and a.driver == "snow"
    b = assess(30, 0.6, 0, 10_000)
    assert b.level == SEVERE and b.driver == "rain"
    assert assess(5, 0, 0, 1).driver == "none"


def test_missing_values_treated_as_zero():
    assert assess(None, None, None, 0).level == LOW


def test_score_stays_inside_level_band():
    for args in [(0, 0, 0), (30, 0, 0), (40, 0, 0), (50, 0, 0), (60, 0, 0), (0, 0.3, 0), (0, 0, 2.5)]:
        a = assess(*args, 0)
        assert a.level <= a.score < a.level + 1
    # load rule raises the score with the level
    assert assess(40, 0, 0, 50_000).score >= SEVERE
