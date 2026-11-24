from channels.db import database_sync_to_async
from .models import Order



@database_sync_to_async
def store_order(data):

    order = Order.objects.create(
        customer_code=data["customer_code"],
        resource_id=data["resource_id"],
        side=data["side"].upper(),
        quantity=data["quantity"],
        remaining_quantity=data["quantity"],
        price=data["price"],
        status="PENDING"
    )

    return order.id



