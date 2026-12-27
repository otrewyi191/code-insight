"""教学示例。仅使用虚构商品与价格，金额单位为分。"""
import logging
from logging.handlers import RotatingFileHandler

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

app = FastAPI()
log = logging.getLogger("quote")
log.setLevel(logging.INFO)
log.addHandler(RotatingFileHandler(
    "/var/log/quote/quote.log", maxBytes=5242880, backupCount=7, encoding="utf-8"
))
PRICES = {"PEN": 350, "BOOK": 2500}


class QuoteRequest(BaseModel):
    requestId: str = Field(pattern=r"^[a-zA-Z0-9-]{1,40}$")
    sku: str
    quantity: int = Field(ge=1, le=100)


@app.post("/v1/quote")
def quote(order: QuoteRequest) -> dict[str, int]:
    unit_price = PRICES.get(order.sku)
    if unit_price is None:
        raise HTTPException(status_code=404, detail="UNKNOWN_SKU")
    log.info("priced requestId=%s", order.requestId)
    return {"cents": unit_price * order.quantity}
