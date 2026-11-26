"""
title: Inventory tests
summary: Covers a successful stock reservation in the demo shop app.
"""

from shop.inventory import reserve


def test_reserve_ok():
    assert reserve("sku-1", 2) == 3
