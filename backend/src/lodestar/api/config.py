from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from lodestar.config.first_start import is_example
from lodestar.config.models import AppConfig

router = APIRouter(prefix="/api", tags=["config"])


class AccountOut(BaseModel):
    name: str
    type: Literal["cash", "bank", "broker", "postal"]
    bucket: str
    is_default: bool


class CategoryOut(BaseModel):
    name: str
    discretionary: bool
    subcategories: list[str]


class BucketOut(BaseModel):
    id: str
    name: str


class ConfigResponse(BaseModel):
    accounts: list[AccountOut]
    categories: list[CategoryOut]
    buckets: list[BucketOut]
    trade_account: str  # the trade form's default account (#102)
    trade_category: str  # a trade's cash line: purchases are recorded as trades (ADR 0023)
    example_plan: bool = False  # config/ is the example copied at a first start (#196)


def get_config(request: Request) -> AppConfig:
    config: AppConfig = request.app.state.config
    return config


@router.get("/config")
def read_config(
    config: Annotated[AppConfig, Depends(get_config)], request: Request
) -> ConfigResponse:
    return ConfigResponse(
        accounts=[AccountOut.model_validate(a.model_dump()) for a in config.accounts],
        categories=[CategoryOut.model_validate(c.model_dump()) for c in config.categories],
        buckets=[BucketOut(id=b.id, name=b.name) for b in config.buckets],
        trade_account=config.settings.portfolio.trade_account,
        trade_category=config.settings.portfolio.trade_cash.category,
        example_plan=is_example(Path(request.app.state.config_dir)),
    )
