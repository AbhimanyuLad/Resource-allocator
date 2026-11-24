import datetime
import threading
import uuid

from .models import Order, Trade
from library.Exchange import Exchange


buy_heap = []
sell_heap = []

exchange_lock = threading.Lock()


def process_order(data):

    # STEP 1: Validate incoming data

    required_fields = [
        "resource_id",
        "row_number",
        "customer_code",
        "side",
        "quantity",
        "price"
    ]

    for field in required_fields:
        if field not in data:
            raise ValueError(f"Missing field: {field}")

    if data["side"] not in ("BUY", "SELL"):
        raise ValueError("Invalid order side")

    if int(data["quantity"]) <= 0:
        raise ValueError("Quantity must be positive")

    if float(data["price"]) <= 0:
        raise ValueError("Price must be positive")


    # STEP 2: Save original order

    original_order = Order.objects.create(
        resource_id=data["resource_id"],
        customer_code=data["customer_code"],
        side=data["side"],
        quantity=data["quantity"],
        price=data["price"]
    )

    order_id = original_order.id


    # STEP 3: Convert into exchange tuple

    order_type = 1 if data["side"] == "BUY" else 0

    order = (
        float(data["price"]),
        datetime.datetime.now(),
        order_id,
        original_order.customer_code,
        int(data["resource_id"]),
        int(data["quantity"]),
        order_type
    )


    # STEP 4: Execute matching engine

    with exchange_lock:
        trades = Exchange.exchange(order, buy_heap, sell_heap)


    # STEP 5: Save generated trades

    for trade in trades:
        trade_id, buy_order_id, sell_order_id, quantity, trade_price, timestamp = trade

        Trade.objects.create(
            buy_order_id=buy_order_id,
            sell_order_id=sell_order_id,
            quantity=quantity,
            trade_price=trade_price,
            transaction_reference=str(uuid.uuid4()),
            transaction_status="COMPLETED",
            transaction_amount=quantity * trade_price
        )

    # STEP 6: Return result

    return {
        "order_id": order_id,
        "trades": [
            {
                "buy_order_id": trade[1],
                "sell_order_id": trade[2],
                "quantity": trade[3],
                "price": trade[4],
                "timestamp": trade[5].isoformat()
            }
            for trade in trades
        ]
    }