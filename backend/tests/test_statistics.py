import numpy as np
import pytest

from app.modules.insights import forecasting
from app.modules.insights.forecasting import Forecast, days_needed, fill_unknown, forecast
from app.modules.insights.statistics import compare_with_usual, surviving, trend_of


def shop(days: int, seed: int = 1, level: float = 100, noise: float = 10) -> np.ndarray:
    """Made-up daily sales with a busy weekend."""
    random = np.random.default_rng(seed)
    weekday = np.array([1, 0.9, 0.9, 1, 1.2, 1.6, 0.4])[np.arange(days) % 7]
    return np.maximum(level * weekday + random.normal(0, noise, days), 0)


def test_a_steady_rise_is_a_trend_and_noise_is_not() -> None:
    rise = trend_of([100, 108, 103, 115, 118, 117, 128, 131, 129, 140, 144, 150])
    assert rise.p_value < 0.001
    assert rise.change == pytest.approx(0.48, abs=0.06)
    one_big_week = trend_of([100, 98, 103, 99, 101, 100, 97, 102, 100, 99, 101, 400])
    assert one_big_week.p_value > 0.05


def test_testing_many_products_does_not_invent_trends() -> None:
    random = np.random.default_rng(7)
    p_values = [trend_of(list(random.normal(100, 20, 12))).p_value for _ in range(500)]
    assert sum(p < 0.05 for p in p_values) > 5
    assert sum(surviving(p_values)) <= 2
    assert surviving([0.0001, *p_values])[0]


def test_unusual_values() -> None:
    history = [100.0, 95, 104, 99, 101, 97, 103]
    ordinary, spike = compare_with_usual(108, history), compare_with_usual(200, history)
    assert ordinary is not None
    assert not ordinary.is_unusual
    assert spike is not None
    assert spike.is_unusual
    assert compare_with_usual(200, history[:5]) is None
    assert compare_with_usual(5, [0.0] * 10) is None


def test_no_forecast_without_enough_history() -> None:
    results = forecast(shop(days_needed(7) - 1), (7, 28))
    assert results[7] == "Needs 77 days of history. There are 76 so far."
    assert isinstance(results[28], str)
    empty = forecast(np.zeros(200), (7,))
    assert empty[7] == "Needs activity on at least 14 days. There are 0."


def test_forecast_follows_the_week_and_reports_its_error() -> None:
    result = forecast(shop(200), (7, 28))[28]
    assert isinstance(result, Forecast)
    assert result.values.shape == (28,)
    # Day 200 is a Friday in this series, so Saturday and Sunday follow.
    assert result.values[1] > 2 * result.values[2]
    assert result.error is not None
    assert result.error < 0.2


def test_a_model_is_used_only_if_it_beats_the_simple_methods() -> None:
    random = np.random.default_rng(3)
    unpredictable = forecast(random.exponential(100, 150), (28,))[28]
    growing = forecast(shop(200) * np.linspace(1, 3, 200), (28,))[28]
    assert isinstance(unpredictable, Forecast)
    assert isinstance(growing, Forecast)
    assert unpredictable.is_simple
    assert not growing.is_simple


def test_the_check_never_sees_the_days_it_predicts(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[int] = []
    original = forecasting._predict

    def spy(name: str, model: object, history: np.ndarray, horizon: int) -> object:
        # Every forecast that is checked stays inside the history it was not given.
        assert len(history) == 200 or len(history) + horizon <= 200
        seen.append(len(history))
        return original(name, model, history, horizon)

    monkeypatch.setattr(forecasting, "_predict", spy)
    forecast(shop(200), (28,))
    checks = forecasting._check_points(200, 28)
    assert sorted(set(seen)) == sorted({*checks, 200})
    final_test, *choosing = checks
    assert all(start + 28 <= final_test for start in choosing)


def test_the_likely_range_holds_about_four_in_five_outcomes() -> None:
    inside = 0
    for seed in range(60):
        series = shop(154, seed=seed, noise=25)
        result = forecast(series[:126], (28,))[28]
        assert isinstance(result, Forecast)
        inside += abs(series[126:].sum() - result.values.sum()) <= result.total_reach
    assert 0.65 <= inside / 60 <= 0.95


def test_days_with_an_empty_shelf_do_not_count_as_no_demand() -> None:
    demand = shop(150, level=20, noise=2)
    known = np.ones(150, dtype=np.bool_)
    sold = demand.copy()
    for start in (40, 80, 120):
        known[start : start + 10] = False
        sold[start : start + 10] = 0
    assert fill_unknown(sold, known)[45] == pytest.approx(demand[45], rel=0.3)
    fair = forecast(sold, (28,), known=known)[28]
    naive = forecast(sold, (28,))[28]
    assert isinstance(fair, Forecast)
    assert isinstance(naive, Forecast)
    truth = 20 * 28
    assert abs(fair.values.sum() - truth) < abs(naive.values.sum() - truth)
