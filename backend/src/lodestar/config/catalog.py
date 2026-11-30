from lodestar.config.models import AppConfig
from lodestar.domain.ledger import Catalog
from lodestar.domain.trades import Category, TradeCategories


def catalog_of(config: AppConfig) -> Catalog:
    """The accounts and categories a ledger line may use."""
    return Catalog(
        accounts=frozenset(a.name for a in config.accounts),
        categories={c.name: frozenset(c.subcategories) for c in config.categories},
    )


def trade_categories_of(config: AppConfig) -> TradeCategories:
    """Where a trade's lines go: settings.yaml → portfolio (issue #102)."""
    portfolio = config.settings.portfolio
    return TradeCategories(
        cash=portfolio.trade_cash.category,
        cash_subcategories={str(k): v for k, v in portfolio.trade_cash.subcategories.items()},
        fees=Category(portfolio.trade_fees.category, portfolio.trade_fees.subcategory),
        taxes=Category(portfolio.trade_taxes.category, portfolio.trade_taxes.subcategory),
    )
