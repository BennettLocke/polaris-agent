"""Fictional inputs shared by the demo and acceptance tests."""

ORDER = {
    "order_id": "S-018",
    "revision": 1,
    "sold": True,
    "confirmed": True,
    "cancelled": False,
    "lines": [
        {
            "sku": "BX01",
            "item": "山水红盒",
            "supplier": "A",
            "ordered": 130,
            "available": 80,
            "pack": 40,
            "unit": "套",
        },
        {
            "sku": "BG01",
            "item": "配套手提袋",
            "supplier": "A",
            "ordered": 30,
            "available": 20,
            "pack": 1,
            "unit": "个",
        },
        {
            "sku": "TN01",
            "item": "银色茶罐",
            "supplier": "B",
            "ordered": 25,
            "available": 15,
            "pack": 1,
            "unit": "个",
        },
    ],
}


def question(text="红色有货吗", sender="customer", mention=False, channel="wecom", room="G-C"):
    return {"text": text, "sender": sender, "mention": mention, "channel": channel, "room": room}
