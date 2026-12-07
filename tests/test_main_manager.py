import main_manager
from main_manager import MainManager

PAYLOAD = {"data": {"item_code": "SKU-9", "item_name": "Blender X", "disabled": 0, "is_stock_item": 1}}


class Recorder:
    calls = []

    def __init__(self, *args):
        self.args = args
        Recorder.calls.append(self)

    async def add_product(self):
        return {"pro_status": "added", "payload": self.args[1]}

    async def update_product(self):
        self.updated = True

    async def delete_product(self):
        self.deleted = True


def stub_item(mm, qty=3, price=250.0):
    async def get_qty(code):
        return qty

    async def get_price(code):
        return price

    mm.item.get_available_qty = get_qty
    mm.item.get_item_price = get_price


async def test_add_product_main_maps_and_adds(monkeypatch):
    monkeypatch.setattr(main_manager, "ProductAddition", Recorder)
    mm = MainManager(PAYLOAD)
    stub_item(mm)
    result = await mm.add_product_main()
    assert result["pro_status"] == "added"
    mapped = result["payload"]
    assert mapped["sku"] == "SKU-9" and mapped["price"] == 250.0 and mapped["quantity"] == 3


async def test_update_product_main(monkeypatch):
    Recorder.calls = []
    monkeypatch.setattr(main_manager, "ProductUpdating", Recorder)
    mm = MainManager(PAYLOAD)
    stub_item(mm, qty=8, price=99.0)
    await mm.update_product_main()
    rec = Recorder.calls[-1]
    assert rec.updated and rec.args[1]["quantity"] == 8 and rec.args[1]["price"] == 99.0


async def test_delete_product_main(monkeypatch):
    Recorder.calls = []
    monkeypatch.setattr(main_manager, "ProductDeleting", Recorder)
    await MainManager(PAYLOAD).delete_product_main()
    rec = Recorder.calls[-1]
    assert rec.args == ("SKU-9",) and rec.deleted
