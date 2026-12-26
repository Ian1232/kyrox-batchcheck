"""Independent checks on the client and the bounds of the local fixture."""

import unittest
from itertools import product

from batchcheck import (
    ALICE,
    BALANCE,
    BLOCK,
    CHAIN,
    DECIMALS,
    OWNER,
    TICKER,
    TOKEN,
    available,
    check_simulation,
    reply,
    review,
    units,
    word,
)


class BatchTests(unittest.TestCase):
    def test_over_by_one(self):
        self.assertEqual(
            review(BALANCE, [(6125000, True), (3875001, True)]),
            "HOLD | line 2 exceeds the shared balance by 0.000001",
        )

    def test_exact(self):
        self.assertEqual(
            review(BALANCE, [(6125000, True), (3875000, True)]),
            "FITS | 0.000000 left (quantity only)",
        )

    def test_first_failing_line(self):
        self.assertEqual(
            review(4, [(1, True), (1, False), (3, True)]),
            "HOLD | line 2 failed its individual dry run",
        )

    def test_all_small_triples(self):
        for a, b, c in product(range(1, 13), repeat=3):
            legs = [(n, True) for n in (a, b, c)]
            self.assertEqual(review(20, legs).startswith("FITS"), a + b + c <= 20)

    def test_invalid_quantity(self):
        for size in [True, -1, 0, 1.5, "7"]:
            with self.assertRaises(ValueError):
                review(BALANCE, [(size, True)])
        with self.assertRaises(ValueError):
            review(BALANCE, [])

    def test_exact_large_balance(self):
        n = 2**64 + 1
        h = {
            "ticker": TICKER,
            "token_address": TOKEN,
            "decimals": DECIMALS,
            "raw_balance": n,
            "balance": 0.0,
        }
        p = {"wallet": OWNER, "chain_id": CHAIN, "environment": "mock", "holdings": [h]}
        self.assertEqual(available(p), n)
        self.assertEqual(units(available(p)), "18446744073709.551617")
        self.assertTrue(review(n, [(n - 1, True), (2, True)]).endswith("0.000001"))
        for change in [
            {"wallet": ALICE},
            {"chain_id": 1},
            {"environment": "live"},
            {"holdings": [h, h]},
            {"holdings": []},
        ]:
            with self.assertRaises(ValueError):
                available(p | change)

    def test_different_simulation_context(self):
        result = {
            "signed": False,
            "broadcast": False,
            "chain_id": CHAIN,
            "block_number": BLOCK,
            "from_wallet": OWNER,
            "to": ALICE,
            "token_address": TOKEN,
            "ticker": TICKER,
            "decimals": DECIMALS,
            "environment": "mock",
            "amount_base_units": 1,
            "would_succeed": True,
        }
        self.assertEqual(check_simulation(result, ALICE, "0.000001"), (1, True))
        for change in [
            {"signed": True},
            {"broadcast": True},
            {"chain_id": 1},
            {"block_number": BLOCK + 1},
            {"ticker": "other"},
            {"to": OWNER},
            {"from_wallet": ALICE},
            {"token_address": OWNER},
            {"decimals": 18},
            {"amount_base_units": 2},
            {"would_succeed": 1},
        ]:
            with self.assertRaises(ValueError):
                check_simulation(result | change, ALICE, "0.000001")

    def test_rpc_is_read_only(self):
        for name in ["eth_sendTransaction", "eth_sendRawTransaction", "personal_sign"]:
            with self.assertRaises(ValueError):
                reply(name, [])

    def test_static_state(self):
        def tx(amount):
            return [
                {
                    "from": OWNER,
                    "to": TOKEN,
                    "data": "0xa9059cbb" + word(int(ALICE, 16)) + word(amount),
                },
                hex(BLOCK),
            ]

        self.assertEqual(reply("eth_call", tx(BALANCE)), "0x" + word(1))
        self.assertEqual(reply("eth_call", tx(BALANCE)), "0x" + word(1))
        self.assertEqual(reply("eth_call", tx(BALANCE + 1)), "0x" + word(0))
        with self.assertRaises(ValueError):
            reply("eth_estimateGas", tx(BALANCE + 1))


if __name__ == "__main__":
    unittest.main()
