from __future__ import annotations
import os, time
from dotenv import load_dotenv
import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from slippagegate.collector import BASE_URL, inspect_mint_rpc
from slippagegate.engine import evaluate_agent_swap

load_dotenv()
mcp = MCPServer("SlippageGate MCP", instructions="Deterministic pre-trade execution & Token-2022 guardrail for Solana AI agents powered by CoinGecko Analyst API + Solana Mainnet RPC.")
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True)

def _cg_headers() -> dict[str, str]:
    key = os.getenv("COINGECKO_API_KEY", "")
    if not key:
        raise ToolError("COINGECKO_API_KEY is missing in environment.")
    return {"x-cg-pro-api-key": key, "accept": "application/json"}

@mcp.tool(annotations=READ_ONLY)
def gate_solana_swap(pool_address: str, token_mint: str, trade_size_usd: float, max_slippage_bps: int = 150) -> dict:
    """Evaluate a Solana swap before signing; returns ALLOW_EXECUTION / REQUIRE_HUMAN_CONFIRM / DENY_SWAP plus max_safe_trade_usd."""
    try:
        headers, rpc_url, now = _cg_headers(), os.getenv("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com"), int(time.time())
        multi = httpx.get(f"{BASE_URL}/onchain/networks/solana/pools/multi/{pool_address}", headers=headers, timeout=20.0)
        multi.raise_for_status()
        items = multi.json().get("data", [])
        if not items:
            raise ToolError(f"Pool {pool_address} not found on CoinGecko Solana onchain API.")
        pdata = items[0]["attributes"]
        ohlcv = httpx.get(f"{BASE_URL}/onchain/networks/solana/pools/{pool_address}/ohlcv/second", params={"aggregate": 1, "limit": 3, "include_empty_intervals": "false"}, headers=headers, timeout=20.0).json().get("data", {}).get("attributes", {}).get("ohlcv_list", [])
        trades = httpx.get(f"{BASE_URL}/onchain/networks/solana/pools/{pool_address}/trades/range", params={"from": now - 3600, "to": now, "include_anomalous": "true"}, headers=headers, timeout=20.0).json().get("data", [])
        _, mint_info = inspect_mint_rpc(rpc_url, token_mint)
        pool_ctx = {"pool_address": pool_address, "pair_name": pdata.get("name", pool_address[:8]), "reserve_usd": float(pdata.get("reserve_in_usd") or 0), "trades_1h_total": len(trades), "trades_1h_anomalous": sum(1 for x in trades if x["attributes"].get("is_anomalous")), "candle_age_sec": (now - int(ohlcv[0][0])) if ohlcv else None}
        return evaluate_agent_swap(pool_ctx, mint_info, trade_size_usd, max_slippage_bps)
    except ToolError:
        raise
    except Exception as exc:
        raise ToolError(f"gate_solana_swap failed: {exc}") from exc

@mcp.tool(annotations=READ_ONLY)
def inspect_token2022_extensions(mint_address: str) -> dict:
    """Inspect Solana Token-2022 epoch-aware transferFeeConfig, transferHook, permanentDelegate, freezeAuthority, and pausableConfig."""
    try:
        slot, info = inspect_mint_rpc(os.getenv("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com"), mint_address)
        return {"rpc_slot": slot, **info}
    except Exception as exc:
        raise ToolError(f"inspect_token2022_extensions failed: {exc}") from exc

@mcp.tool(annotations=READ_ONLY)
def discover_safe_solana_pools(min_reserve_usd: float = 50000.0, trade_size_usd: float = 1000.0, max_slippage_bps: int = 150, limit: int = 5) -> dict:
    """Use CoinGecko Analyst Megafilter to discover deep Solana pools that satisfy the agent's slippage budget."""
    try:
        resp = httpx.get(f"{BASE_URL}/onchain/pools/megafilter", params={"networks": "solana", "reserve_in_usd_min": min_reserve_usd, "sort": "h24_volume_usd_desc", "page": 1}, headers=_cg_headers(), timeout=20.0)
        resp.raise_for_status()
        candidates = []
        for p in resp.json().get("data", [])[:limit]:
            a = p["attributes"]
            res = evaluate_agent_swap({"pool_address": a["address"], "pair_name": a.get("name"), "reserve_usd": float(a.get("reserve_in_usd") or 0), "trades_1h_total": 10, "trades_1h_anomalous": 0, "candle_age_sec": 10}, {"mint": a["address"]}, trade_size_usd, max_slippage_bps)
            candidates.append({"pool_address": a["address"], "pair_name": a.get("name"), "reserve_usd": res["reserve_usd"], "effective_cost_bps": res["effective_cost_bps"], "max_safe_trade_usd": res["max_safe_trade_usd"], "decision": res["decision"]})
        return {"count": len(candidates), "candidates": candidates, "attribution": "Powered by CoinGecko API"}
    except Exception as exc:
        raise ToolError(f"discover_safe_solana_pools failed: {exc}") from exc

if __name__ == "__main__":
    mcp.run()
