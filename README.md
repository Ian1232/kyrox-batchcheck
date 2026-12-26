# BatchCheck for KYROX

**Can two transfers each pass a dry run and still exceed the same balance?** Yes. In this demo, Alice and Bob draw from ten mock units. They need one base unit more than the account holds. Changing just the last digit makes the two quantities fit.

![Uncut terminal replay of KYROX tool discovery, the two requests, the corrected batch and the negative control](batchcheck.gif)

[Original terminal recording](batchcheck.cast) · [Client and fixture](batchcheck.py) · [Nine local tests](test_batchcheck.py)

## Try it locally

Use a clean directory with Git and Python 3.12. The setup downloads this client, KYROX and its pinned dependencies. The actual run uses only stdio, temporary files and the loopback interface.

```sh
git clone https://github.com/Ian1232/kyrox-batchcheck.git
git clone https://github.com/SAIFew/kyrox.git
git -C kyrox checkout --detach e2a8a6ac44c2fb4698bff057d0ae9cf037665990
python3.12 -m venv .venv
.venv/bin/python -m pip install -r kyrox/services/mcp-server/requirements-lock.txt
.venv/bin/python kyrox-batchcheck/batchcheck.py kyrox/services/mcp-server/server.py
.venv/bin/python -m unittest discover -s kyrox-batchcheck -v
```

Add `--demo` to the client command for reading pauses. To replay the original recording, run `asciinema play kyrox-batchcheck/batchcheck.cast`. The GIF is a rendering of that recording with agg 1.9.0.

## What to look for

| Requests for tAAPL | Individual simulations | BatchCheck |
| --- | --- | --- |
| 6.125000 and 3.875001 | Pass, pass | HOLD on row 2. The batch exceeds the balance by 0.000001. |
| 6.125000 and 3.875000 | Pass, pass | FITS with 0.000000 left. The first result is reused. |
| 10.000001 alone | ERC-20 false return | HOLD on row 1. The individual dry run failed. |

A successful run ends with `PASS`, ten `eth_call` requests and three gas estimates. The failed control is intentional. The client rejects unexpected errors and exits nonzero if the checks fail.

## How it works

1. The Python MCP client launches the [unmodified KYROX server](https://github.com/SAIFew/kyrox/blob/e2a8a6ac44c2fb4698bff057d0ae9cf037665990/services/mcp-server/server.py) in a child process. It discovers the available tools and requires three of them.
2. It fetches token metadata via `get_stock_info` and reads `raw_balance` via `get_portfolio`. The quantity check uses integers throughout.
3. It calls `simulate_transaction` four times and verifies the sender, payee, asset, quantity, scale, chain, fixture block and unsigned status. Each simulation sees the original balance. The client subtracts passing amounts in row order and reports the first shortfall.
4. The negative control makes the ERC-20 call return false. KYROX reports that result and skips the gas estimate. A transport failure cannot satisfy this control.

The client supplies a temporary mock catalog and points `BASE_RPC_URL` at an ephemeral HTTP server on `127.0.0.1`. It disables dotenv loading in the child. The fixture implements a small set of read requests at fixed state for chain 84532. It never forwards requests. All addresses and balances are fictional. No keys or network accounts are required.

**Limits.** This is a quantity check in a static fixture. The fixture does not execute bytecode. The client cannot reserve balances, sequence nonces, model concurrent state changes or predict live settlement.

Tested on macOS arm64 with Python 3.12.16, MCP 1.30.0 and web3 8.0.0. OpenAI Codex assisted with implementation, tests and documentation.
