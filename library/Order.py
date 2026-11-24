
class Order:

    def __init__(self, order_id, user_id, resource, order_type, quantity, price, side, timestamp):
        self.order_id = order_id
        self.user_id = user_id
        self.resource = resource
        self.order_type = order_type
        self.quantity = quantity
        self.price = price
        self.side = side
        self.timestamp = timestamp

        self.remaining_quantity = quantity
        self.status = "PENDING"


    # Creating a new order
    @staticmethod
    def create_order(order_id, user_id, resource, order_type, side, quantity, price, timestamp):
        order = Order(order_id, user_id, resource, order_type, quantity, price, side, timestamp)

        if not Order.validate_order(order):
            print("Invalid order")
            raise ValueError("Invalid order")

        return order

    # Validating the order
    @staticmethod
    def validate_order(order):

        # Validate tuple-based order
        if isinstance(order, tuple):

            if order[0] <= 0 or order[5] <= 0:
                return False

            if order[6] not in (0, 1):
                return False

            if not order[4]:
                return False

            return True

        # Validate Order object
        if order.quantity <= 0 or order.price <= 0:
            return False

        if order.side not in ["BUY", "SELL"]:
            return False

        if not order.resource:
            return False

        return True








    