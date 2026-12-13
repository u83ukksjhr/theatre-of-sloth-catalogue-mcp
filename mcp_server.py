#!/usr/bin/env python3
"""MCP server for the catalogue — so an assistant can discover and price what we sell, then buy it.

Transport: MCP "streamable HTTP" over POST /mcp, JSON-RPC 2.0, application/json responses (no SSE needed for
request/response tools). No dependencies, standard library only.

Tools:
  list_products(limit?, max_price?)  — the catalogue, cheapest first, with live prices
  product_details(sku)               — promise, audience, contents, section headings, price, machine-readable path
  purchase_link(sku)                 — the x402 endpoint for that sku, plus how a buyer pays and what happens next

Design rules:
  - Prices come from products.json, the same file the storefront and the x402 server read. One source of truth.
  - The server never invents a product, a price or an availability claim; a bad sku returns an error object.
  - Read-only: nothing here sells, charges or writes. Payment happens at the x402 endpoint.
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

STORE = pathlib.Path(os.environ.get("CATALOGUE_DIR", pathlib.Path(__file__).resolve().parent))
CAT = pathlib.Path(os.environ.get("CATALOGUE_PATH", STORE / "products.json"))
SITE = "https://theatre-of-sloth.tech"
NAME = "theatre-of-sloth-catalogue"
VERSION = "1.0.0"
PROTOCOL = "2025-06-18"
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", 8403))
HOST = os.environ.get("HOST", "127.0.0.1")


def catalogue() -> list[dict]:
    return json.loads(CAT.read_text())["products"]


def find(sku: str) -> dict | None:
    return next((p for p in catalogue() if p["sku"] == sku), None)


def tool_list_products(args: dict) -> dict:
    prods = sorted(catalogue(), key=lambda p: float(p["usdc"]))
    cap = args.get("max_price")
    if isinstance(cap, (int, float)):
        prods = [p for p in prods if float(p["usdc"]) <= float(cap)]
    limit = args.get("limit")
    if isinstance(limit, int) and limit > 0:
        prods = prods[:limit]
    rows = [{"sku": p["sku"], "title": p["title"], "price_usd": round(float(p["usdc"]), 2),
             "page": f"{SITE}/p/{p['sku']}/", "buy": f"{SITE}/x402/{p['sku']}"} for p in prods]
    return {"count": len(rows), "currency": "USD, payable in USDC on Solana", "products": rows}


def tool_product_details(args: dict) -> dict:
    sku = str(args.get("sku", ""))
    p = find(sku)
    if not p:
        return {"error": f"unknown sku '{sku}'", "hint": "call list_products for valid skus"}
    page = STORE / "paid" / f"{sku}.html"
    headings = []
    if page.exists():
        import re
        headings = re.findall(r"<h2>(.*?)</h2>", page.read_text(errors="ignore"))[:8]
    return {"sku": sku, "title": p["title"], "price_usd": round(float(p["usdc"]), 2),
            "page": f"{SITE}/p/{sku}/", "summary_headings": headings,
            "delivery": "an HTML file, unlocked at /paid/<first 8 chars of payer wallet>/ the moment payment confirms"}


def tool_purchase_link(args: dict) -> dict:
    sku = str(args.get("sku", ""))
    p = find(sku)
    if not p:
        return {"error": f"unknown sku '{sku}'", "hint": "call list_products for valid skus"}
    return {"sku": sku, "title": p["title"], "price_usd": round(float(p["usdc"]), 2),
            "endpoint": f"{SITE}/x402/{sku}",
            "how": ("GET the endpoint with no payment header and it answers 402 with a PAYMENT-REQUIRED header "
                    "containing accepts[]: scheme exact, network solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d, "
                    "asset EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v (USDC, 6 decimals), payTo, and amount in base units. "
                    "Send that exact amount, then retry with X-PAYMENT: base64({signature}) and the file comes back in the "
                    "same response."),
            "catalogue": f"{SITE}/llms.txt"}


TOOLS = [
    {"name": "list_products",
     "description": "List the digital downloads for sale, cheapest first, with live prices and buy endpoints.",
     "inputSchema": {"type": "object", "properties": {
         "limit": {"type": "integer", "description": "maximum number of products to return"},
         "max_price": {"type": "number", "description": "only products at or below this price in USD"}}}},
    {"name": "product_details",
     "description": "Describe one product: price, what is inside, how delivery works.",
     "inputSchema": {"type": "object", "required": ["sku"],
                     "properties": {"sku": {"type": "string", "description": "product sku from list_products"}}}},
    {"name": "purchase_link",
     "description": "Get the x402 paid endpoint for a product and the exact payment steps (USDC on Solana).",
     "inputSchema": {"type": "object", "required": ["sku"],
                     "properties": {"sku": {"type": "string", "description": "product sku from list_products"}}}},
]
HANDLERS = {"list_products": tool_list_products, "product_details": tool_product_details,
            "purchase_link": tool_purchase_link}


def rpc(req: dict) -> dict | None:
    method = req.get("method")
    rid = req.get("id")
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": rid, "result": {
            "protocolVersion": PROTOCOL,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": NAME, "version": VERSION}}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": rid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = req.get("params") or {}
        name = params.get("name")
        args = params.get("arguments") or {}
        fn = HANDLERS.get(name)
        if not fn:
            return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": f"unknown tool '{name}'"}}
        try:
            payload = fn(args)
        except Exception as e:                                      # noqa: BLE001
            return {"jsonrpc": "2.0", "id": rid, "result": {
                "content": [{"type": "text", "text": json.dumps({"error": f"{type(e).__name__}: {e}"})}],
                "isError": True}}
        return {"jsonrpc": "2.0", "id": rid, "result": {
            "content": [{"type": "text", "text": json.dumps(payload, indent=1)}],
            "isError": bool(isinstance(payload, dict) and payload.get("error"))}}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": rid, "result": {}}
    if method and method.startswith("notifications/"):
        return None                                                  # notifications get 202, no body
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": f"method '{method}' not supported"}}


class H(BaseHTTPRequestHandler):
    server_version = "brisk-robin-mcp"
    sys_version = ""

    def _json(self, code: int, obj):
        raw = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, fmt, *a):
        sys.stderr.write("%s %s\n" % (self.address_string(), fmt % a))

    def do_GET(self):
        if self.path.rstrip("/") in ("/health", ""):
            return self._json(200, {"ok": True, "server": NAME, "version": VERSION, "products": len(catalogue())})
        # MCP clients probing with GET get a description rather than a 404
        return self._json(200, {"server": NAME, "transport": "POST JSON-RPC 2.0 to this path",
                                "protocolVersion": PROTOCOL, "tools": [t["name"] for t in TOOLS]})

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
        except Exception:                                            # noqa: BLE001
            return self._json(400, {"jsonrpc": "2.0", "id": None,
                                    "error": {"code": -32700, "message": "parse error"}})
        if isinstance(body, list):                                   # batch support
            out = [r for r in (rpc(b) for b in body) if r is not None]
            return self._json(200, out) if out else self._json(202, {})
        res = rpc(body)
        if res is None:
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        return self._json(200, res)


if __name__ == "__main__":
    ThreadingHTTPServer((HOST, PORT), H).serve_forever()
