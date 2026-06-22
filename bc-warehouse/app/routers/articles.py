"""HTTP surface of the Warehouse BC.

The read route and its response shape come from the Lesson 5 API contract:
`GET /articles/{article_id}` is the extracted equivalent of OpenCart's
`index.php?route=product/product&product_id=N`. The response mirrors the
aggregate: id, sku, name (Catalog projection), price (snapshot), quantity,
stock_status (derived), variants. No description — that is Catalog's.

The write routes are the contract the monolith's wrapper (Block 3) drives:
per-counter set / decrement / restock, for the base article and for a single
variant. Each goes through the aggregate, so the invariants apply, then saves.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.dependencies import get_article_repository
from domain.article import Article
from ports.repository import ArticleNotFoundError, ArticleRepository
from usecases import stock

router = APIRouter()


class MoneyResponse(BaseModel):
    amount_cents: int
    currency: str


class VariantStockResponse(BaseModel):
    id: int
    quantity: int
    subtract: bool


class ArticleResponse(BaseModel):
    id: int
    sku: str
    name: str
    price: MoneyResponse
    quantity: int
    stock_status: str
    variants: list[VariantStockResponse]


class QuantityBody(BaseModel):
    quantity: int = Field(ge=0)


class AmountBody(BaseModel):
    amount: int = Field(gt=0)


def _to_response(article: Article) -> ArticleResponse:
    return ArticleResponse(
        id=article.id,
        sku=str(article.sku),
        name=article.name,
        price=MoneyResponse(amount_cents=article.price.amount_cents, currency=article.price.currency),
        quantity=article.quantity.value,
        stock_status=article.stock_status.value,
        variants=[
            VariantStockResponse(id=v.id, quantity=v.quantity.value, subtract=v.subtract)
            for v in article.variants
        ],
    )


async def _run(coro) -> ArticleResponse:
    """Run a use case, mapping domain errors to HTTP status codes."""
    try:
        article = await coro
    except ArticleNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        # oversell, unknown variant, invalid value — a domain rule said no
        raise HTTPException(status_code=409, detail=str(exc))
    return _to_response(article)


@router.get("/articles/{article_id}", response_model=ArticleResponse)
async def get_article(
    article_id: int,
    repo: ArticleRepository = Depends(get_article_repository),
) -> ArticleResponse:
    try:
        article = await repo.find_by_id(article_id)
    except ArticleNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    # Deliberate demo bug (TS-1042): a read regression scoped to a single product
    # (id 28), so the back office surfaces a real warehouse stack trace while the
    # rest of the storefront keeps working. The "primary variant" telemetry reads
    # the first variant of a product that has none.
    if article.id == 28:
        _primary = article.variants[0].quantity.value  # IndexError: product has no variants
    return _to_response(article)


@router.put("/articles/{article_id}/quantity", response_model=ArticleResponse)
async def set_quantity(
    article_id: int,
    body: QuantityBody,
    repo: ArticleRepository = Depends(get_article_repository),
) -> ArticleResponse:
    return await _run(stock.set_quantity(repo, article_id, body.quantity))


@router.put("/articles/{article_id}/variants/{variant_id}/quantity", response_model=ArticleResponse)
async def set_variant_quantity(
    article_id: int,
    variant_id: int,
    body: QuantityBody,
    repo: ArticleRepository = Depends(get_article_repository),
) -> ArticleResponse:
    return await _run(stock.set_variant_quantity(repo, article_id, variant_id, body.quantity))


@router.post("/articles/{article_id}/decrement", response_model=ArticleResponse)
async def decrement(
    article_id: int,
    body: AmountBody,
    repo: ArticleRepository = Depends(get_article_repository),
) -> ArticleResponse:
    return await _run(stock.decrement(repo, article_id, body.amount))


@router.post("/articles/{article_id}/restock", response_model=ArticleResponse)
async def restock(
    article_id: int,
    body: AmountBody,
    repo: ArticleRepository = Depends(get_article_repository),
) -> ArticleResponse:
    return await _run(stock.restock(repo, article_id, body.amount))


@router.post("/articles/{article_id}/variants/{variant_id}/decrement", response_model=ArticleResponse)
async def decrement_variant(
    article_id: int,
    variant_id: int,
    body: AmountBody,
    repo: ArticleRepository = Depends(get_article_repository),
) -> ArticleResponse:
    return await _run(stock.decrement_variant(repo, article_id, variant_id, body.amount))


@router.post("/articles/{article_id}/variants/{variant_id}/restock", response_model=ArticleResponse)
async def restock_variant(
    article_id: int,
    variant_id: int,
    body: AmountBody,
    repo: ArticleRepository = Depends(get_article_repository),
) -> ArticleResponse:
    return await _run(stock.restock_variant(repo, article_id, variant_id, body.amount))
