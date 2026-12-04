"""Autonomous Solana Agent Adaptation Loop using SlippageGate MCP tools."""
import json
from pathlib import Path
from slippagegate.engine import evaluate_agent_swap

def run_agent_loop():
    snap = json.loads(Path("docs/snapshot.json").read_text())
    thin = snap["traces"][-1]
    print(f"[Agent] Attempting $1,000 swap on {thin['pool']['pair_name']} (liq=${thin['pool']['reserve_usd']:,.2f})...")
    r1 = evaluate_agent_swap(thin["pool"], thin["mint_info"], trade_size_usd=1000, max_slippage_bps=150)
    print(f"[SlippageGate MCP] -> {r1['decision']} | cost={r1['effective_cost_bps']} bps | max_safe=${r1['max_safe_trade_usd']} | reasons={r1['reasons']}")
    if r1["decision"] == "DENY_SWAP":
        safe_pool = snap["traces"][0]
        print(f"[Agent] Rerouting via discover_safe_solana_pools() -> {safe_pool['pool']['pair_name']} (liq=${safe_pool['pool']['reserve_usd']:,.2f})...")
        r2 = evaluate_agent_swap(safe_pool["pool"], safe_pool["mint_info"], trade_size_usd=1000, max_slippage_bps=150)
        print(f"[SlippageGate MCP] -> {r2['decision']} | cost={r2['effective_cost_bps']} bps | max_safe=${r2['max_safe_trade_usd']}")

if __name__ == "__main__":
    run_agent_loop()
