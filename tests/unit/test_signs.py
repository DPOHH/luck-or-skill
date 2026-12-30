"""The seven signs, and whether the rating agrees with them."""

from types import SimpleNamespace

import pytest

from luck_or_skill.indicators.value import Estimate, FairValue
from luck_or_skill.scoring.model import Factor
from luck_or_skill.signs import ASPECTS, BETTER, FITS, OPINION, UNCLEAR, WORSE, read_signs

PARTS = ("technical", "volume_pressure", "options", "news")


def analysis(scores=(5, 5, 5, 5), overall=5.0, own=None, target=None, warnings=(), pushes=None):
    estimates = [Estimate("Future earnings", own, own, own, "")] if own else []
    estimates += [Estimate(OPINION, target, target, target, "")] if target else []
    factors = [
        Factor(k, k, 5, missing="gone") if s is None else Factor(k, k, s)
        for k, s in zip(PARTS, scores, strict=True)
    ]
    outlook = SimpleNamespace(
        value=FairValue(estimates, [], None, list(warnings)) if estimates else None,
        drivers=[SimpleNamespace(push=p) for p in pushes or []],
    )
    return SimpleNamespace(
        factors=factors, overall=SimpleNamespace(score=overall), price=100.0, outlook=outlook
    )


def ways(a):
    return {s.key: s.way for s in read_signs(a).signs}


def test_every_aspect_is_read_in_order():
    assert [s.key for s in read_signs(analysis()).signs] == list(ASPECTS)


def test_parts_lean_at_the_same_limits_as_the_labels():
    found = ways(analysis(scores=(6, 4, 5.9, None)))
    assert [found[k] for k in PARTS] == [1, -1, 0, None]
    assert ways(analysis(scores=(5.96, 5, 5, 5)))["technical"] == 1  # shown as 6.0


@pytest.mark.parametrize(("own", "way"), [(110.1, 1), (105, 0), (89.9, -1), (None, None)])
def test_fair_value(own, way):
    assert ways(analysis(own=own))["value"] == way


def test_an_unsure_fair_value_does_not_count():
    sign = read_signs(analysis(own=300, warnings=["methods disagree"])).signs[4]
    assert sign.way == 0
    assert "too unsure" in sign.reading


@pytest.mark.parametrize(("target", "way"), [(115.1, 1), (108, 0), (99, -1), (None, None)])
def test_analyst_targets(target, way):
    found = ways(analysis(target=target))
    assert found["analysts"] == way
    assert found["value"] is None  # opinions never count as our own estimate


@pytest.mark.parametrize(
    ("pushes", "way"),
    [([1, 1, 0], 1), ([1, 0, 0], 0), ([-1, -1, 1], 0), ([-1, -1], -1), ([], None)],
)
def test_wider_market(pushes, way):
    assert ways(analysis(pushes=pushes))["market"] == way


def test_rating_is_checked_against_the_signs():
    up = {"own": 150, "target": 150}
    assert read_signs(analysis(overall=5.0, **up)).check == BETTER
    assert read_signs(analysis(scores=(7, 7, 5, 5), overall=6.0)).check == FITS
    assert read_signs(analysis(scores=(3, 3, 5, 5), overall=4.5)).check == WORSE
    assert read_signs(analysis(scores=(7, 5, 5, 5), overall=5.5)).check == FITS
    assert read_signs(analysis(scores=(3, 5, 5, 5), overall=3.9)).check == UNCLEAR


def test_without_prices_only_the_parts_are_read():
    a = analysis()
    a.outlook = None
    assert read_signs(a).known == 4
