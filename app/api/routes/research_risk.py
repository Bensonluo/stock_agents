"""Personal research risk tags and portfolio limit endpoints."""

from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.services.research import risk_limits, risk_tags

router = APIRouter()


def now():
    return datetime.now(UTC)


class Tag(BaseModel):
    tag: str = Field(min_length=1, max_length=100)
    label: str = Field(min_length=1, max_length=200)
    confirmed: bool
    kind: Literal['confirmed_assumption', 'historical_correlation', 'user_stress'] = 'confirmed_assumption'
    expected_version: int = Field(default=0, ge=0)


class Limit(BaseModel):
    portfolio_id: str
    metric: Literal['max_single_weight', 'sector_weight', 'unclassified_share']
    scope: str | None = None
    threshold: str
    expected_version: Literal[0] = 0


class LimitUpdate(BaseModel):
    threshold: str
    expected_version: int = Field(ge=1)


class Evaluation(BaseModel):
    portfolio_id: str


@router.get('/theses/{thesis_id}/risk-tags')
def tags(thesis_id: str):
    return {'items': risk_tags.list_tags(thesis_id, now=now())}


@router.post('/theses/{thesis_id}/risk-tags')
def add_tag(thesis_id: str, body: Tag):
    return risk_tags.put_tag(thesis_id, body.model_dump(), now=now())


@router.delete('/theses/{thesis_id}/risk-tags/{tag}', status_code=204)
def remove_tag(thesis_id: str, tag: str, expected_version: int = Query(ge=1)):
    risk_tags.delete_tag(thesis_id, tag, expected_version, now=now())


@router.get('/risk/shared')
def shared(portfolio_id: str):
    return {'items': risk_tags.shared_risks(portfolio_id, now=now())}


@router.post('/risk-limits')
def create(body: Limit):
    return risk_limits.create_limit(body.model_dump(), now=now())


@router.get('/risk-limits')
def limits(portfolio_id: str):
    return {'items': risk_limits.list_limits(portfolio_id, now=now())}


@router.post('/risk-limits/evaluate')
def evaluate(body: Evaluation):
    return {'items': risk_limits.evaluate_limits(body.portfolio_id, now=now())}


@router.put('/risk-limits/{limit_id}')
def update(limit_id: str, body: LimitUpdate):
    return risk_limits.update_limit(limit_id, body.threshold, body.expected_version, now=now())


@router.delete('/risk-limits/{limit_id}', status_code=204)
def delete(limit_id: str, expected_version: int = Query(ge=1)):
    risk_limits.update_limit(limit_id, None, expected_version, now=now(), delete=True)
