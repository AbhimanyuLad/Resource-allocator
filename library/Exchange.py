import heapq
from .order_types import Order as OrderType
import uuid
import datetime
from .Order import Order


class Exchange:

    def __init__(self):
        self.buy_heap = [] # Max heap for buy orders (highest price has priority)
        self.sell_heap = [] # Min heap for sell orders (lowest price has priority)

    order_counter = 0 # generating unique order ids for orders that don't have one yet


    @classmethod   # method operating on the class itself, not on an instance of the class  
    def get_counter(cls): # method to get the current value of the order counter and increment it for the next order
        number_assigned = cls.order_counter
        cls.order_counter += 1
        return number_assigned
    


    @staticmethod
    def get_buy_and_sell_orders(order: OrderType, buy_heap: list[OrderType], sell_heap: list[OrderType]) -> tuple[OrderType|None, OrderType|None]:
        
        sell_order: OrderType|None = None if order[6] else order   # code[6] = 1 (BUY)
        buy_order: OrderType|None = order if order[6] else None   # code[6] = 0 (SELL)

        if sell_order is None: # if the current order is a buy order, we need to check if there are any sell orders in the sell_heap
            sell_order = sell_heap[0] if sell_heap else None  # checks if heap is empty or not

        if buy_order is None: # if the current order is a sell order, we need to check if there are any buy orders in the buy_heap
            buy_order = buy_heap[0] if buy_heap else None

        return buy_order, sell_order # It returns a tuple containing the buy order and sell order, which can be used to determine if a trade can occur.


    @staticmethod
    def assign_order_id(order: OrderType):
        if order[2]: 
            return order
        
        return (
            order[0],
            order[1],
            Exchange.get_counter(),
            order[3],
            order[4],
            order[5],
            order[6],
        )
    

    @staticmethod
    def can_exchange(buy_order: OrderType|None, sell_order: OrderType|None) -> bool:
        return bool(buy_order and sell_order and abs(buy_order[0]) and sell_order[0] and sell_order[0] <= abs(buy_order[0]) and abs(buy_order[4]) == sell_order[4])


    @staticmethod
    def get_trade_price(buy_order: OrderType, sell_order: OrderType) -> float:
        return (abs(abs(buy_order[0]) - sell_order[0]) / 2) + min(abs(buy_order[0]), sell_order[0])


    @staticmethod
    def adjust_order_quantity(quantity: int, order: OrderType) -> OrderType:
        return (
            order[0],
            order[1],
            order[2],
            order[3],
            order[4],
            max(order[5] - quantity, 0),
            order[6],
        )
    

# A heap is a data structure that helps us quickly access the highest-priority element.
#Python's heapq is a min-heap by default, so a common implementation stores negative buy prices to give higher-priced BUY orders priority.


    
    @staticmethod
    def exchange(order: OrderType, buy_heap: list[OrderType], sell_heap: list[OrderType]):

        if not Order.validate_order(order): # check if order is valid or not
            raise ValueError("Invalid order")
        
        buy_order, sell_order = Exchange.get_buy_and_sell_orders(order, buy_heap, sell_heap)
        if buy_order:
            buy_order = Exchange.assign_order_id(buy_order)

        if sell_order:
            sell_order = Exchange.assign_order_id(sell_order)

        # Identify which order is incoming and which is already in a heap
        if order[6] == 1: current_order = buy_order
        else: current_order = sell_order
        can_exchange = Exchange.can_exchange(buy_order, sell_order)
        trades = []

        while can_exchange:

            quantity_to_adjust = min(buy_order[5], sell_order[5])
            adjusted_buy_order = Exchange.adjust_order_quantity(quantity_to_adjust, buy_order)
            adjusted_sell_order = Exchange.adjust_order_quantity(quantity_to_adjust, sell_order)

            # Update only the EXISTING order in its heap
            if current_order[6]:  # Incoming BUY
                if adjusted_sell_order[5] == 0:
                    heapq.heappop(sell_heap)
                else:
                    heapq.heapreplace(sell_heap, adjusted_sell_order)

                current_order = adjusted_buy_order

            else:  # Incoming SELL
                if adjusted_buy_order[5] == 0:
                    heapq.heappop(buy_heap)
                else:
                    heapq.heapreplace(buy_heap, adjusted_buy_order)

                current_order = adjusted_sell_order

            # Register trade
            trade_price = Exchange.get_trade_price(buy_order, sell_order)

            trades.append((
                str(uuid.uuid4()),  # Unique Trade ID
                buy_order[2],
                sell_order[2],
                quantity_to_adjust,
                trade_price,
                datetime.datetime.now()
            ))

            # Stop if incoming order is completely fulfilled
            if current_order[5] == 0: break

            # Find next matching order
            next_buy_order, next_sell_order = Exchange.get_buy_and_sell_orders(current_order, buy_heap, sell_heap)
            buy_order, sell_order = next_buy_order, next_sell_order
            can_exchange = Exchange.can_exchange(buy_order, sell_order)

        # Insert remaining incoming order into its respective heap
        if current_order[5] > 0:

            if current_order[6]:  # BUY
                current_order = (
                    -current_order[0],
                    current_order[1],
                    current_order[2],
                    current_order[3],
                    current_order[4],
                    current_order[5],
                    current_order[6]
                )

                heapq.heappush(buy_heap, current_order)

            else:  # SELL
                heapq.heappush(sell_heap, current_order)

        return trades




#------------------------------------------------------------------------------------------------------------------------------

