import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from app.api.dependencies import allowed
from app.core.context import Context
from app.core.permissions import Permission
from app.core.schemas import Page
from app.modules.insights import anomalies, customers, forecasts, jobs, stock, trends
from app.modules.insights.schemas import (
    AnomalyOutput,
    AnomalyReview,
    Changes,
    CustomerInsights,
    Forecasts,
    ProductPerformance,
    StockInsights,
    Trends,
)

router = APIRouter(prefix="/organizations/{organization_id}/insights", tags=["Insights"])
VIEW = Permission.INSIGHTS_VIEW


@router.get("/forecasts")
def read_forecasts(ctx: Context = allowed(VIEW)) -> Forecasts:
    return forecasts.overview(ctx, jobs.is_refreshing(ctx))


@router.post("/refresh", status_code=202)
def refresh_insights(ctx: Context = allowed(VIEW)) -> None:
    jobs.request_refresh(ctx)


@router.get("/trends")
def read_trends(ctx: Context = allowed(VIEW), branch_id: uuid.UUID | None = None) -> Trends:
    return trends.trends(ctx, branch_id)


@router.get("/changes")
def read_changes(
    since: date, until: date, ctx: Context = allowed(VIEW), branch_id: uuid.UUID | None = None
) -> Changes:
    return trends.changes(ctx, since, until, branch_id)


@router.get("/products")
def read_product_performance(
    since: date, until: date, ctx: Context = allowed(VIEW), branch_id: uuid.UUID | None = None
) -> ProductPerformance:
    return trends.product_performance(ctx, since, until, branch_id)


@router.get("/stock")
def read_stock_insights(
    branch_id: uuid.UUID,
    ctx: Context = allowed(VIEW),
    cover_days: Annotated[int, Query(ge=1, le=180)] = stock.DEFAULT_COVER_DAYS,
) -> StockInsights:
    return stock.stock_insights(ctx, branch_id, cover_days)


@router.get("/customers")
def read_customer_insights(
    ctx: Context = allowed(VIEW), branch_id: uuid.UUID | None = None
) -> CustomerInsights:
    return customers.customer_insights(ctx, branch_id)


@router.get("/anomalies")
def read_anomalies(
    ctx: Context = allowed(VIEW),
    branch_id: uuid.UUID | None = None,
    status: Literal["open", "reviewed"] | None = None,
    cursor: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> Page[AnomalyOutput]:
    return anomalies.list_anomalies(ctx, branch_id, status, cursor, limit)


@router.post("/anomalies/{anomaly_id}/review")
def review_anomaly(
    anomaly_id: uuid.UUID, data: AnomalyReview, ctx: Context = allowed(VIEW)
) -> AnomalyOutput:
    return anomalies.review(ctx, anomaly_id, data)
