"""Request and response bodies, validated by Pydantic."""
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

# Money is kept exact (Decimal) and sent as a plain JSON number, e.g. 27.5.
Money = Annotated[Decimal, PlainSerializer(float, return_type=float, when_used="json")]


class OrderItemIn(BaseModel):
    product_id: str = Field(min_length=1, max_length=64, examples=["p1"])
    quantity: int = Field(ge=1, le=1000, examples=[2])


class OrderIn(BaseModel):
    region: Literal["AMER", "EMEA", "APAC"] | None = None
    user_id: str = Field(min_length=1, max_length=64, examples=["u1"])
    items: list[OrderItemIn] = Field(min_length=1, max_length=50)


class OrderItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    product_id: str
    name: str
    unit_price: Money
    quantity: int


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    region: str | None = None
    user_id: str
    status: str
    total: Money
    created_at: datetime
    items: list[OrderItemOut]
