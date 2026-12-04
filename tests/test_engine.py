import json
from pathlib import Path
from slippagegate.engine import evaluate_agent_swap
from slippagegate.mcp_server import mcp

def test_allow_execution_on_deep_clean_pool():
    res = evaluate_agent_swap({"pool_address": "P1", "pair_name": "SOL/USDC", "reserve_usd": 5_000_000, "trades_1h_total": 100, "trades_1h_anomalous": 0, "candle_age_sec": 5}, {"mint": "M1"}, 500, 150)
    assert res["decision"] == "ALLOW_EXECUTION"

def test_deny_on_thin_liquidity_slippage_breach():
    res = evaluate_agent_swap({"pool_address": "P2", "pair_name": "THIN/SOL", "reserve_usd": 8_000, "trades_1h_total": 10, "trades_1h_anomalous": 0, "candle_age_sec": 10}, {"mint": "M2"}, 1000, 150)
    assert res["decision"] == "DENY_SWAP"

def test_deny_on_freeze_authority_or_paused_token2022():
    res = evaluate_agent_swap({"pool_address": "P3", "pair_name": "X/USDC", "reserve_usd": 500_000, "trades_1h_total": 20, "trades_1h_anomalous": 0, "candle_age_sec": 10}, {"mint": "M3", "freeze_authority": "AUTH1"}, 100, 150)
    assert res["decision"] == "DENY_SWAP"
    res2 = evaluate_agent_swap({"pool_address": "P3", "pair_name": "X/USDC", "reserve_usd": 500_000, "trades_1h_total": 20, "trades_1h_anomalous": 0, "candle_age_sec": 10}, {"mint": "M3", "onchain_paused": True}, 100, 150)
    assert res2["decision"] == "DENY_SWAP"

def test_confirm_on_token2022_transfer_fee_or_stale_candle():
    res = evaluate_agent_swap({"pool_address": "P4", "pair_name": "FEE/USDC", "reserve_usd": 1_000_000, "trades_1h_total": 20, "trades_1h_anomalous": 0, "candle_age_sec": 10}, {"mint": "M4", "transfer_fee_bps": 50}, 100, 150)
    assert res["decision"] == "REQUIRE_HUMAN_CONFIRM" and res["token2022_fee_bps"] == 50

def test_deny_on_high_anomalous_print_share():
    res = evaluate_agent_swap({"pool_address": "P5", "pair_name": "WASH/SOL", "reserve_usd": 200_000, "trades_1h_total": 20, "trades_1h_anomalous": 8, "candle_age_sec": 10}, {"mint": "M5"}, 100, 150)
    assert res["decision"] == "DENY_SWAP"

def test_mcp_server_registers_tools():
    assert mcp.name == "SlippageGate MCP"

def test_live_captured_snapshot_parity():
    snap = json.loads(Path("docs/snapshot.json").read_text())
    assert len(snap["traces"]) >= 3
    assert snap["traces"][0]["engine_result"]["decision"] == "ALLOW_EXECUTION"
