"""Weather risk classification, exactly as specified in the brief.

Levels are ordered integers so they can be compared and averaged:
    0 Low, 1 Moderate, 2 High, 3 Severe, 4 No Travel

Band edges are half-open: a value equal to the lower edge of a band belongs to that band
(25 mph is Moderate, 35 mph is High). The No Travel edge is ">=" for wind (">= 55 mph") and
">" for rain and snow ("> 1.00", "> 3.0"), as written in the brief.

Each weather condition is one row in CONDITIONS, so adding another (visibility, ice) means
adding a row, not new branches.
"""

from __future__ import annotations

from dataclasses import dataclass

LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL = range(5)
LEVEL_NAMES = ["Low", "Moderate", "High", "Severe", "No Travel"]


@dataclass(frozen=True)
class Condition:
    name: str
    edges: tuple[float, float, float]  # lower edges of Moderate, High, Severe
    no_travel: float
    no_travel_inclusive: bool  # True: value >= no_travel; False: value > no_travel

    def level(self, value: float) -> int:
        if value > self.no_travel or (self.no_travel_inclusive and value == self.no_travel):
            return NO_TRAVEL
        return sum(1 for edge in self.edges if value >= edge)

    def score(self, value: float) -> float:
        """Continuous 0..4 where each band edge lands on an integer; used only for heatmap shading."""
        if self.level(value) == NO_TRAVEL:
            return 4.0
        points = (0.0, *self.edges, self.no_travel)
        for i in range(4):
            lo, hi = points[i], points[i + 1]
            if value < hi:
                return i + (value - lo) / (hi - lo)
        return 3.999  # exactly on a non-inclusive No Travel edge (e.g. rain == 1.00)


WIND = Condition("wind", (25.0, 35.0, 45.0), 55.0, no_travel_inclusive=True)  # mph
RAIN = Condition("rain", (0.10, 0.25, 0.50), 1.00, no_travel_inclusive=False)  # in/hr
SNOW = Condition("snow", (0.5, 1.0, 2.0), 3.0, no_travel_inclusive=False)  # in/hr
# Order sets the tie-break for "driver" when two conditions share the top level: wind, then snow
# (more dangerous for a truck than rain at the same level), then rain.
CONDITIONS = (WIND, SNOW, RAIN)


@dataclass(frozen=True)
class LoadRule:
    min_mph: float
    max_mph: float  # exclusive
    over_lb: float
    level: int
    text: str

    def applies(self, mph: float, load_lb: float) -> bool:
        return self.min_mph <= mph < self.max_mph and load_lb > self.over_lb


# ">= 55 mph is No Travel for any load" is already the wind No Travel band.
LOAD_RULES = (
    LoadRule(45, 55, 30_000, NO_TRAVEL, "45-54 mph wind with load over 30,000 lb"),
    LoadRule(35, 45, 40_000, SEVERE, "35-44 mph wind with load over 40,000 lb"),
)


def wind_level(mph: float) -> int:
    return WIND.level(mph)


def rain_level(in_hr: float) -> int:
    return RAIN.level(in_hr)


def snow_level(in_hr: float) -> int:
    return SNOW.level(in_hr)


def load_adjusted_wind_level(mph: float, load_lb: float) -> tuple[int, str | None]:
    """Wind level after the load rules. Returns (level, rule description or None)."""
    base = WIND.level(mph)
    for rule in LOAD_RULES:
        if rule.applies(mph, load_lb) and rule.level > base:
            return rule.level, rule.text
    return base, None


@dataclass(frozen=True)
class Assessment:
    level: int
    wind: int
    rain: int
    snow: int
    driver: str  # which condition set the level: wind / rain / snow / none
    load_rule: str | None
    score: float  # continuous 0..4 used for the heatmap, always inside the level's band

    @property
    def name(self) -> str:
        return LEVEL_NAMES[self.level]


def assess(wind_mph: float | None, rain_in_hr: float | None, snow_in_hr: float | None, load_lb: float) -> Assessment:
    values = {
        "wind": max(0.0, wind_mph or 0.0),
        "rain": max(0.0, rain_in_hr or 0.0),
        "snow": max(0.0, snow_in_hr or 0.0),
    }
    wind, rule = load_adjusted_wind_level(values["wind"], load_lb)
    levels = {"wind": wind, "rain": RAIN.level(values["rain"]), "snow": SNOW.level(values["snow"])}
    level = max(levels.values())
    driver = "none" if level == LOW else next(c.name for c in CONDITIONS if levels[c.name] == level)

    raw = max(c.score(values[c.name]) for c in CONDITIONS)
    score = min(max(raw, float(level)), level + 0.999)  # load rules can lift the level above the raw ramp
    return Assessment(
        level=level,
        wind=levels["wind"],
        rain=levels["rain"],
        snow=levels["snow"],
        driver=driver,
        load_rule=rule if driver == "wind" else None,
        score=round(score, 3),
    )
