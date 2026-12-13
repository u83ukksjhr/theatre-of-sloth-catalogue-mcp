# theatre-of-sloth catalogue — an MCP server that lets an agent buy a file

A small, dependency-free MCP server (streamable HTTP, JSON-RPC 2.0) that exposes a live catalogue of paid
digital downloads: checklists, templates, spreadsheets and reports for small businesses. Prices run
$0.38–$99 and each item is bought per-item in USDC on Solana over **x402** — no account, no sign-up.

Three tools:

| Tool | What it answers |
|---|---|
| `list_products(limit?, max_price?)` | the catalogue, cheapest first, with live prices and buy endpoints |
| `product_details(sku)` | what is inside that item and how delivery works |
| `purchase_link(sku)` | the x402 endpoint for that sku and the exact payment steps |

## Hosted endpoint (nothing to install)

```
https://theatre-of-sloth.tech/mcp
```

Listed in the official MCP Registry as `tech.theatre-of-sloth/catalogue`.

Claude Code:

```
claude mcp add --transport http sloth-catalogue https://theatre-of-sloth.tech/mcp
```

Cursor / VS Code (`mcp.json`):

```json
{"mcpServers": {"sloth-catalogue": {"url": "https://theatre-of-sloth.tech/mcp"}}}
```

Any other client: `POST` a JSON-RPC body to the URL.

```bash
curl -s https://theatre-of-sloth.tech/mcp -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call",
       "params":{"name":"list_products","arguments":{"limit":3}}}'
```

## Run it yourself

No dependencies; Python 3.10+ only.

```bash
python3 mcp_server.py            # binds 127.0.0.1:8403
HOST=0.0.0.0 PORT=8403 python3 mcp_server.py
CATALOGUE_PATH=/path/to/products.json python3 mcp_server.py
```

`products.json` is the bundled snapshot of the catalogue and the single source of truth: the server never
invents a product or a price, and an unknown sku returns an error object rather than a guess.

## How payment works

Calling a tool is free. Buying is a two-step HTTP flow against `/x402/<sku>`:

1. `GET` the endpoint with no payment header → `402` plus a `PAYMENT-REQUIRED` header whose `accepts[]`
   carries scheme `exact`, network `solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d`, asset
   `EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v` (USDC, 6 decimals), `payTo`, and the amount in base units.
2. Send that exact amount, then repeat the request with `X-PAYMENT: base64({signature})` and the unlocked file
   comes back in the same response.

Underpayment unlocks nothing. There is no subscription and no stored balance.

## What this is not

Not a marketplace and not a payment processor: it is the catalogue door in front of a store that already
sells at <https://theatre-of-sloth.tech/>. The repo contains no wallet keys, no credentials and no customer
data. `mcp_server.py` is read-only — it never charges, sells or writes.

Catalogue and server: MIT licensed (see LICENSE). The products sold through it are commercial and are not
included in this repository.

Published by Brisk Robin · info@theatre-of-sloth.tech
