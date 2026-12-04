from __future__ import annotations
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

def D(v: Any) -> Decimal: return Decimal(str(v))
def q2(v: Decimal) -> str: return str(v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))

def evaluate_agent_swap(
    pool: dict[str, Any],
    mint_info: dict[str, Any],
    trade_size_usd: str | float,
    max_slippage_bps: int = 150,
    max_candle_age_sec: int = 900,
) -> dict[str, Any]:
    size = D(trade_size_usd)
    if size <= 0:
        raise ValueError("trade_size_usd must be > 0")
    if int(max_slippage_bps) <= 0:
        raise ValueError("max_slippage_bps must be > 0")

    reserve = D(pool.get("reserve_usd") or 0)
    fee_bps = int(mint_info.get("transfer_fee_bps") or 0)
    total_trades = int(pool.get("trades_1h_total") or 0)
    anom_trades = int(pool.get("trades_1h_anomalous") or 0)
    candle_age = pool.get("candle_age_sec")

    # Conservative CPMM pool-depth impact approximation + active Token-2022 transfer fee
    half_liq = reserve / D(2) if reserve > 0 else D(0)
    impact_bps = (size / (half_liq + size) * D(10000)) if half_liq > 0 else D(10000)
    effective_cost_bps = impact_bps + D(fee_bps)
    anom_pct = (D(anom_trades) * D(100) / D(total_trades)) if total_trades > 0 else D(0)

    # Closed-form max safe trade size under (max_slippage_bps - fee_bps)
    avail_bps = D(max(0, int(max_slippage_bps) - fee_bps))
    if reserve >= D(10000) and avail_bps > 0 and avail_bps < D(10000):
        max_safe = (half_liq * avail_bps) / (D(10000) - avail_bps)
    else:
        max_safe = D(0)

    deny_reasons, confirm_reasons = [], []
    if mint_info.get("onchain_paused"):
        deny_reasons.append("TOKEN2022_PAUSED_ONCHAIN")
    if mint_info.get("default_account_frozen"):
        deny_reasons.append("TOKEN2022_DEFAULT_ACCOUNT_FROZEN")
    if reserve < D(10000):
        deny_reasons.append("CRITICAL_THIN_LIQUIDITY_UNDER_10K")
    if effective_cost_bps > D(max_slippage_bps):
        deny_reasons.append(f"EFFECTIVE_SLIPPAGE_EXCEEDS_CAP_{int(effective_cost_bps)}BPS_GT_{int(max_slippage_bps)}BPS")
    if total_trades >= 10 and anom_pct >= D(35):
        deny_reasons.append(f"HIGH_ANOMALOUS_PRINT_SHARE_{q2(anom_pct)}PCT")

    if mint_info.get("freeze_authority"):
        confirm_reasons.append("ACTIVE_FREEZE_AUTHORITY_ISSUER_CONTROL")
    if mint_info.get("mint_authority"):
        confirm_reasons.append("ACTIVE_MINT_AUTHORITY_SUPPLY_DILUTION_RISK")
    if mint_info.get("permanent_delegate"):
        confirm_reasons.append("TOKEN2022_PERMANENT_DELEGATE_CLAWBACK_RISK")
    if mint_info.get("transfer_hook_program"):
        confirm_reasons.append("TOKEN2022_ACTIVE_TRANSFER_HOOK")
    if fee_bps > 0:
        confirm_reasons.append(f"TOKEN2022_TRANSFER_FEE_{fee_bps}BPS")
    if candle_age is None or int(candle_age) > max_candle_age_sec:
        confirm_reasons.append("STALE_1S_CANDLE_OBSERVATION")

    decision = "DENY_SWAP" if deny_reasons else ("REQUIRE_HUMAN_CONFIRM" if confirm_reasons else "ALLOW_EXECUTION")
    return {
        "decision": decision,
        "pool_address": pool.get("pool_address"),
        "pair_name": pool.get("pair_name"),
        "token_mint": mint_info.get("mint"),
        "trade_size_usd": q2(size),
        "max_slippage_bps": int(max_slippage_bps),
        "max_safe_trade_usd": q2(max_safe),
        "reserve_usd": q2(reserve),
        "estimated_impact_bps": q2(impact_bps),
        "token2022_fee_bps": fee_bps,
        "effective_cost_bps": q2(effective_cost_bps),
        "anomalous_trade_share_pct": q2(anom_pct),
        "candle_age_sec": candle_age,
        "reasons": deny_reasons + confirm_reasons if (deny_reasons or confirm_reasons) else ["ALL_PRE_TRADE_CHECKS_PASSED"],
    }
