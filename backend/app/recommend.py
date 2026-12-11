"""Recommendation templates per label x zone. Owner: Siddharth. Output shape: contracts/fixtures/recommendations.json."""


def recommendations(db_path) -> list[dict]:
    raise NotImplementedError

# Estimated annual savings: data_engine.analytics.montecarlo.savings_range (Sohan). Observed excess: sum(actual - expected).
