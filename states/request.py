from aiogram.fsm.state import State, StatesGroup


class RequestStates(StatesGroup):
    warehouse = State()
    category = State()
    subcategory = State()
    amount = State()
    comment = State()
    file = State()
    confirm = State()
