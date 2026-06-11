"""HTTP surface of the Warehouse BC.

The route shape and the response model come from the Lesson 5 API contract:
`GET /articles/{article_id}` is the extracted equivalent of OpenCart's
`index.php?route=product/product&product_id=N`. The response mirrors the
aggregate: id, sku, name (Catalog projection), price (snapshot), quantity,
stock_status (derived), variants. No description — that is Catalog's.

The handler is deliberately not implemented. It exists so the contract is
visible — and so the facade has a real route to hit — and returns 501 until
the application code lands in Block 4 and persistence in Block 5.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ports.repository import ArticleRepository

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


def get_article_repository() -> ArticleRepository:
    """Dependency provider for the repository port. No adapter is wired yet."""
    raise HTTPException(
        status_code=501,
        detail=(
            "Warehouse BC is up, but this route has no implementation yet: "
            "application code lands in Block 4, persistence in Block 5."
        ),
    )


@router.get("/articles/{article_id}", response_model=ArticleResponse)
async def get_article(
    article_id: int,
    repo: ArticleRepository = Depends(get_article_repository),
) -> ArticleResponse:
    raise NotImplementedError  # unreachable until get_article_repository is wired
