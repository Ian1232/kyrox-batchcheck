"""BatchCheck | Offline KYROX stdio client with a fixed loopback ERC-20 fixture."""

import argparse
import asyncio
import json
import sys
import tempfile
from collections import Counter
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

# Deliberately fictional. The same balance is visible to every independent eth_call.
OWNER, ALICE, BOB, TOKEN = ("0x" + c * 40 for c in "1234")
CHAIN, BLOCK, DECIMALS, BALANCE = 84532, 827, 6, 10_000_000
TICKER = "tAAPL"
TOOLS = {"get_stock_info", "get_portfolio", "simulate_transaction"}


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def word(n):
    return f"{n:064x}"


def reply(method, args):
    """Small deterministic JSON-RPC double. No relay or write methods."""
    if method == "web3_clientVersion":
        return "BatchCheck/1"
    if method == "eth_chainId":
        return hex(CHAIN)
    if method == "eth_blockNumber":
        return hex(BLOCK)
    if method == "eth_getCode" and args[0] == TOKEN:
        return "0x6000"
    if method == "eth_getTransactionCount" and args == [OWNER, "pending"]:
        return "0x7"
    if method in ("eth_call", "eth_estimateGas"):
        tx = args[0]
        require(tx["to"] == TOKEN, "wrong mock contract")
        data = tx["data"]
        if method == "eth_call" and data == "0x313ce567":
            return "0x" + word(DECIMALS)
        if method == "eth_call" and data == "0x70a08231" + word(int(OWNER, 16)):
            return "0x" + word(BALANCE)
        require(args[1] == hex(BLOCK) and tx["from"] == OWNER, "wrong context")
        require(len(data) == 138 and data[:10] == "0xa9059cbb", "unknown call")
        require(data[10:74] in (word(int(ALICE, 16)), word(int(BOB, 16))), "payee")
        sufficient = 0 < int(data[74:], 16) <= BALANCE
        if method == "eth_call":
            return "0x" + word(int(sufficient))
        require(sufficient, "insufficient mock balance")
        return hex(51000)
    raise ValueError("outside the read-only fixture")


@contextmanager
def loopback():
    seen = Counter()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 16384:
                self.send_error(400)
                return
            req = json.loads(self.rfile.read(size))
            answer = {"jsonrpc": "2.0", "id": req["id"]}
            method = req["method"]
            seen[method] += 1
            try:
                answer["result"] = reply(method, req["params"])
            except (KeyError, ValueError, TypeError, IndexError):
                seen["rejected"] += 1
                answer["error"] = {"code": -32602, "message": "unsupported fixture call"}
            data = json.dumps(answer).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", seen
        finally:
            server.shutdown()
            worker.join()


def units(n):
    q, r = divmod(abs(n), 10**DECIMALS)
    return ("-" if n < 0 else "") + f"{q}.{r:0{DECIMALS}d}"


def available(portfolio):
    require(portfolio["wallet"] == OWNER and portfolio["chain_id"] == CHAIN, "source")
    require(portfolio["environment"] == "mock", "fixture only")
    (hold,) = portfolio["holdings"]
    require(hold["ticker"] == TICKER and hold["token_address"] == TOKEN, "asset")
    require(hold["decimals"] == DECIMALS, "scale")
    raw = hold["raw_balance"]
    require(type(raw) is int and raw >= 0, "raw balance")
    return raw


def check_simulation(result, payee, amount):
    require(result["signed"] is False and result["broadcast"] is False, "dry run only")
    require(result["chain_id"] == CHAIN and result["block_number"] == BLOCK, "snapshot")
    require(result["from_wallet"] == OWNER and result["to"] == payee, "parties")
    require(result["token_address"] == TOKEN and result["ticker"] == TICKER, "asset")
    require(result["decimals"] == DECIMALS and result["environment"] == "mock", "units")
    raw = result["amount_base_units"]
    require(type(raw) is int and raw > 0 and units(raw) == amount, "transfer size")
    require(type(result["would_succeed"]) is bool, "missing decision")
    return raw, result["would_succeed"]


def review(balance, legs):
    """This checks quantity only. It never reserves tokens or allocates nonces."""
    require(type(balance) is int and balance >= 0 and legs, "empty batch or balance")
    remaining = balance
    for i, (size, success) in enumerate(legs, start=1):
        require(type(size) is int and size > 0, "invalid quantity")
        if success is not True:
            return f"HOLD | line {i} failed its individual dry run"
        remaining -= size
        if remaining < 0:
            return f"HOLD | line {i} exceeds the shared balance by {units(-remaining)}"
    return f"FITS | {units(remaining)} left (quantity only)"


async def demo(session, delay):
    async def show(text):
        print(text, flush=True)
        if delay:
            await asyncio.sleep(delay)

    async def call(tool, **params):
        require(tool in TOOLS, "unexpected tool")
        answer = await session.call_tool(tool, params)
        result = answer.structuredContent
        require(not answer.isError and isinstance(result, dict), f"{tool} failed")
        if "error" in result:
            require(
                tool == "simulate_transaction"
                and result.get("simulation_status") == "erc20_false_return"
                and result.get("would_succeed") is False
                and result.get("erc20_transfer_returned") is False,
                f"{tool} returned an unexpected error",
            )
        return result

    info = (await session.initialize()).serverInfo
    names = {t.name for t in (await session.list_tools()).tools}
    require(TOOLS <= names, "missing KYROX tools")
    await show(f"  tools/list      {info.name} {info.version}  /  {len(names)} discovered")
    stock = await call("get_stock_info", ticker=TICKER)
    require(stock["token_address"] == TOKEN and stock["decimals"] == DECIMALS, "metadata")
    await show(f"  get_stock_info  {stock['ticker']}  /  {stock['decimals']} decimals")
    total = available(await call("get_portfolio", wallet=OWNER))
    await show(f"  get_portfolio   {units(total)} {TICKER} available  /  mock account A")

    async def simulate(label, to, amount):
        result = await call(
            "simulate_transaction", from_wallet=OWNER, ticker=TICKER, to=to, amount=amount
        )
        size, ok = check_simulation(result, to, amount)
        require(ok or result["simulation_status"] == "erc20_false_return", "unexpected failure")
        status = "OK" if ok else "FAILED"
        await show(
            f"  simulate_transaction    {label:8} {amount:>10}   {status:6}   block {result['block_number']}"
        )
        return size, ok

    await show("\n01  Do two successful dry runs fit together?")
    first = await simulate("Alice", ALICE, "6.125000")
    second = await simulate("Bob", BOB, "3.875001")
    require(first[1] and second[1], "expected two individual passes")
    decision = review(total, [first, second])
    await show("    " + decision)
    require(decision.endswith("by 0.000001"), "expected one unit over")

    await show("\n02  Correct line 2 by one base unit. Keep line 1.")
    corrected = await simulate("Bob", BOB, "3.875000")
    decision = review(total, [first, corrected])
    await show("    " + decision)
    require(decision.startswith("FITS | 0.000000"), "expected exact fit")

    await show("\n03  Control: test a single oversized line against the same fixture.")
    oversized = await simulate("Alice", ALICE, "10.000001")
    require(not oversized[1], "expected false ERC-20 result")
    await show("    " + review(total, [oversized]))


async def run(server, delay):
    require(server.is_file(), "pass the path to services/mcp-server/server.py")
    print("BATCHCHECK  /  KYROX over MCP stdio  /  loopback RPC fixture 84532\n", flush=True)
    with tempfile.TemporaryDirectory() as tmp, loopback() as (url, seen):
        stocks = Path(tmp, "stocks.json")
        stocks.write_text(
            json.dumps(
                [
                    {
                        "ticker": TICKER,
                        "stock": "Test Apple",
                        "reference_value": 230,
                        "token_address": TOKEN,
                        "decimals": DECIMALS,
                    }
                ]
            )
        )
        params = StdioServerParameters(
            command=sys.executable,
            args=["-B", "-s", str(server.resolve())],
            cwd=tmp,
            env={
                "BASE_RPC_URL": url,
                "BASE_RPC_TIMEOUT": "3",
                "KYROX_STOCKS_FILE": str(stocks),
                "KYROX_LOG_DIR": tmp,
                "PYTHON_DOTENV_DISABLED": "1",
                "HOME": tmp,
            },
        )
        with tempfile.TemporaryFile(mode="w+") as err:
            async with (
                stdio_client(params, errlog=err) as streams,
                ClientSession(*streams) as session,
            ):
                await demo(session, delay)
        require(not seen["rejected"], "unexpected RPC method or argument")
        require(seen["eth_estimateGas"] == 3, "expected three positive estimates")
        print(
            f"\nPASS  /  {seen['eth_call']} eth_call  /  {seen['eth_estimateGas']} estimates  /  0 signed  /  0 broadcast",
            flush=True,
        )
        if delay:
            await asyncio.sleep(delay * 2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("server", type=Path)
    parser.add_argument("--demo", action="store_true", help="pause briefly between rows")
    args = parser.parse_args()
    asyncio.run(run(args.server, 1.25 if args.demo else 0))
