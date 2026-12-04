from __future__ import annotations
import os, time
from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer
import httpx
from slippagegate.collector import BASE_URL, inspect_mint_rpc
from slippagegate.engine import evaluate_agent_swap

load_dotenv()
mcp = MCPServer("SlippageGate MCP")

@mcp.tool()
def gate_solana_swap(pool_address: str, token_mint: str, trade_size_usd: float, max_slippage_bps: int = 150) -> dict:
    """Deterministic pre-execution swap guardrail for Solana AI agents."""
    cg_key = os.environ["COINGECKO_API_KEY"]
    rpc_url = os.getenv("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com")
    headers = {"x-cg-pro-api-key": cg_key, "accept": "application/json"}
    now = int(time.time())
    pdata = httpx.get(f"{BASE_URL}/onchain/networks/solana/pools/multi/{pool_address}", headers=headers, timeout=20.0).json()["data"][0]["attributes"]
    ohlcv = httpx.get(f"{BASE_URL}/onchain/networks/solana/pools/{pool_address}/ohlcv/second", params={"aggregate": 1, "limit": 3, "include_empty_intervals": "false"}, headers=headers, timeout=20.0).json().get("data", {}).get("attributes", {}).get("ohlcv_list", [])
    trades = httpx.get(f"{BASE_URL}/onchain/networks/solana/pools/{pool_address}/trades/range", params={"from": now - 3600, "to": now, "include_anomalous": "true"}, headers=headers, timeout=20.0).json().get("data", [])
    _, mint_info = inspect_mint_rpc(rpc_url, token_mint)
    pool_ctx = {
        "pool_address": pool_address, "pair_name": pdata.get("name", pool_address[:8]),
        "reserve_usd": float(pdata.get("reserve_in_usd") or 0),
        "trades_1h_total": len(trades), "trades_1h_anomalous": sum(1 for x in trades if x["attributes"].get("is_anomalous")),
        "candle_age_sec": (now - int(ohlcv[0][0])) if ohlcv else None,
    }
    return evaluate_agent_swap(pool_ctx, mint_info, trade_size_usd, max_slippage_bps)

@mcp.tool()
def inspect_token2022_extensions(mint_address: str) -> dict:
    """Inspect Solana Token-2022 transferFeeConfig, permanentDelegate, freezeAuthority, and pausableConfig."""
    rpc_url = os.getenv("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com")
    slot, info = inspect_mint_rpc(rpc_url, mint_address)
    return {"rpc_slot": slot, **info}

if __name__ == "__main__":
    mcp.run()
