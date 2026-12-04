import asyncio, json
from pathlib import Path
import pytest
from slippagegate.collector import parse_mint_account, TOKEN_2022
from slippagegate.engine import evaluate_agent_swap
from slippagegate.mcp_server import mcp

def test_allow_execution_and_max_safe_trade_size():
    res = evaluate_agent_swap({"pool_address": "P1", "pair_name": "SOL/USDC", "reserve_usd": 5_000_000, "trades_1h_total": 100, "trades_1h_anomalous": 0, "candle_age_sec": 5}, {"mint": "M1"}, 500, 150)
    assert res["decision"] == "ALLOW_EXECUTION" and float(res["max_safe_trade_usd"]) > 35000

def test_invalid_inputs_rejected():
    with pytest.raises(ValueError):
        evaluate_agent_swap({"reserve_usd": 100000}, {"mint": "M1"}, 0, 150)
    with pytest.raises(ValueError):
        evaluate_agent_swap({"reserve_usd": 100000}, {"mint": "M1"}, 100, 0)

def test_deny_on_thin_liquidity_slippage_breach():
    res = evaluate_agent_swap({"pool_address": "P2", "pair_name": "THIN/SOL", "reserve_usd": 8_000, "trades_1h_total": 10, "trades_1h_anomalous": 0, "candle_age_sec": 10}, {"mint": "M2"}, 1000, 150)
    assert res["decision"] == "DENY_SWAP" and res["max_safe_trade_usd"] == "0.00"

def test_regulated_rwa_freeze_authority_is_confirm_not_honeypot_deny():
    res = evaluate_agent_swap({"pool_address": "P3", "pair_name": "SPYx/USDC", "reserve_usd": 1_900_000, "trades_1h_total": 20, "trades_1h_anomalous": 0, "candle_age_sec": 10}, {"mint": "M3", "freeze_authority": "AUTH1"}, 1000, 150)
    assert res["decision"] == "REQUIRE_HUMAN_CONFIRM" and "ACTIVE_FREEZE_AUTHORITY_ISSUER_CONTROL" in res["reasons"]

def test_onchain_paused_and_default_frozen_hard_deny():
    assert evaluate_agent_swap({"reserve_usd": 500_000, "trades_1h_total": 20, "candle_age_sec": 10}, {"mint": "M3", "onchain_paused": True}, 100, 150)["decision"] == "DENY_SWAP"
    assert evaluate_agent_swap({"reserve_usd": 500_000, "trades_1h_total": 20, "candle_age_sec": 10}, {"mint": "M3", "default_account_frozen": True}, 100, 150)["decision"] == "DENY_SWAP"

def test_stale_candle_and_transfer_fee_require_confirm():
    r_fee = evaluate_agent_swap({"reserve_usd": 1_000_000, "trades_1h_total": 20, "candle_age_sec": 10}, {"mint": "M4", "transfer_fee_bps": 50}, 100, 150)
    assert r_fee["decision"] == "REQUIRE_HUMAN_CONFIRM" and r_fee["token2022_fee_bps"] == 50
    r_stale = evaluate_agent_swap({"reserve_usd": 1_000_000, "trades_1h_total": 20, "candle_age_sec": 1200}, {"mint": "M4"}, 100, 150)
    assert r_stale["decision"] == "REQUIRE_HUMAN_CONFIRM" and "STALE_1S_CANDLE_OBSERVATION" in r_stale["reasons"]

def test_deny_on_high_anomalous_print_share():
    res = evaluate_agent_swap({"reserve_usd": 200_000, "trades_1h_total": 20, "trades_1h_anomalous": 8, "candle_age_sec": 10}, {"mint": "M5"}, 100, 150)
    assert res["decision"] == "DENY_SWAP"

def test_epoch_aware_token2022_parser():
    mock_val = {"owner": TOKEN_2022, "data": {"parsed": {"info": {"extensions": [
        {"extension": "transferFeeConfig", "state": {"olderTransferFee": {"epoch": 500, "transferFeeBasisPoints": 25}, "newerTransferFee": {"epoch": 900, "transferFeeBasisPoints": 250}}},
        {"extension": "transferHook", "state": {"programId": "HookProg111"}},
        {"extension": "defaultAccountState", "state": {"accountState": "frozen"}},
    ]}}}}
    early = parse_mint_account("M", mock_val, current_epoch=700)
    late = parse_mint_account("M", mock_val, current_epoch=905)
    assert early["transfer_fee_bps"] == 25 and late["transfer_fee_bps"] == 250
    assert early["transfer_hook_program"] == "HookProg111" and early["default_account_frozen"] is True

def test_mcp_server_registers_all_3_tools():
    tools = asyncio.run(mcp.list_tools())
    names = {t.name for t in tools}
    assert {"gate_solana_swap", "inspect_token2022_extensions", "discover_safe_solana_pools"} <= names

def test_live_snapshot_shows_all_3_verdicts():
    snap = json.loads(Path("docs/snapshot.json").read_text())
    verdicts = {t["engine_result"]["decision"] for t in snap["traces"]}
    assert {"ALLOW_EXECUTION", "REQUIRE_HUMAN_CONFIRM", "DENY_SWAP"} <= verdicts
