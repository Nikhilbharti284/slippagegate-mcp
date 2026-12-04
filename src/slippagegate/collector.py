from __future__ import annotations
import json, os, sqlite3, time
from datetime import datetime, timezone
from pathlib import Path
import httpx
from dotenv import load_dotenv
from slippagegate.engine import evaluate_agent_swap

BASE_URL = "https://pro-api.coingecko.com/api/v3"
TOKEN_2022 = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"

WATCH_TARGETS = [
    {
        "label": "Blue-Chip Control (SOL / USDC)",
        "pool_address": "3ucNos4NbumPLZNWztqGHNFFgkHeRMBQAVemeeomsUxv",
        "token_mint": "So11111111111111111111111111111111111111112",
        "test_trade_usd": 500,
    },
    {
        "label": "Token-2022 Equity (SPYx / USDC)",
        "pool_address": "D6bf6s5vM42M4jY8q5r2vH9Q8L3Z1kX7c2d6e8f9a1b2",
        "token_mint": "XsoCS1TfEyfFhfvj8EtZ528L3CaKBDBRqRapnBbDF2W",
        "test_trade_usd": 1000,
        "resolve_from_mint": True,
    },
    {
        "label": "Long-Tail RWA Quote ($STONK / SPYx)",
        "pool_address": "7a8xxAJBELDo6P9dikSYctdw6ce8F4mWr3ahcAD8Ao49",
        "token_mint": "XsoCS1TfEyfFhfvj8EtZ528L3CaKBDBRqRapnBbDF2W",
        "test_trade_usd": 25000,
    },
]

def _iso_ts(val: str) -> int:
    return int(datetime.fromisoformat(val.replace("Z", "+00:00")).timestamp())

def inspect_mint_rpc(rpc_url: str, mint: str) -> tuple[int, dict]:
    res = httpx.post(rpc_url, json={"jsonrpc": "2.0", "id": 1, "method": "getAccountInfo", "params": [mint, {"encoding": "jsonParsed"}]}, timeout=25.0).json()["result"]
    slot = int(res["context"]["slot"])
    val = res.get("value") or {}
    owner = val.get("owner", "")
    info = ((val.get("data") or {}).get("parsed") or {}).get("info") or {}
    exts = info.get("extensions", [])
    fee_bps, paused, perm_del = 0, False, False
    for e in exts:
        name = e.get("extension", "")
        st = e.get("state") or {}
        if name == "transferFeeConfig":
            fee_bps = int(((st.get("newerTransferFee") or st.get("olderTransferFee") or {}).get("transferFeeBasisPoints")) or 0)
        elif name == "pausableConfig":
            paused = bool(st.get("paused"))
        elif name == "permanentDelegate" and st.get("delegate"):
            perm_del = True
    return slot, {
        "mint": mint, "is_token_2022": owner == TOKEN_2022, "owner": owner,
        "mint_authority": info.get("mintAuthority"), "freeze_authority": info.get("freezeAuthority"),
        "transfer_fee_bps": fee_bps, "onchain_paused": paused, "permanent_delegate": perm_del,
        "extensions": [e.get("extension") for e in exts],
    }

def collect_snapshot(db_path: str = "data/slippagegate.db", out_json: str = "docs/snapshot.json") -> dict:
    load_dotenv()
    cg_key = os.environ["COINGECKO_API_KEY"]
    rpc_url = os.getenv("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com")
    headers = {"x-cg-pro-api-key": cg_key, "accept": "application/json"}
    captured_at = int(time.time())

    # 1. Discover a thin long-tail pool dynamically from CoinGecko megafilter
    mega = httpx.get(f"{BASE_URL}/onchain/pools/megafilter", params={"networks": "solana", "sort": "h24_tx_count_desc", "reserve_in_usd_max": 9000, "page": 1}, headers=headers, timeout=25.0).json().get("data", [])
    thin_pool = next((p for p in mega if float(p["attributes"].get("reserve_in_usd") or 0) > 500), mega[0] if mega else None)

    targets = list(WATCH_TARGETS)
    if thin_pool:
        base_id = (((thin_pool.get("relationships") or {}).get("base_token") or {}).get("data") or {}).get("id", "")
        targets.append({
            "label": f"Thin Long-Tail Pool ({thin_pool['attributes'].get('name')})",
            "pool_address": thin_pool["attributes"]["address"],
            "token_mint": base_id.replace("solana_", "") if base_id else "So11111111111111111111111111111111111111112",
            "test_trade_usd": 1000,
        })

    # Resolve SPYx primary pool dynamically
    for t in targets:
        if t.get("resolve_from_mint"):
            p0 = httpx.get(f"{BASE_URL}/onchain/networks/solana/tokens/{t['token_mint']}/pools", headers=headers, timeout=25.0).json()["data"][0]
            t["pool_address"] = p0["attributes"]["address"]

    addrs = [t["pool_address"] for t in targets]
    multi = {p["attributes"]["address"]: p["attributes"] for p in httpx.get(f"{BASE_URL}/onchain/networks/solana/pools/multi/{','.join(addrs)}", headers=headers, timeout=25.0).json().get("data", [])}

    traces, rpc_slot = [], 0
    for t in targets:
        addr = t["pool_address"]
        attrs = multi.get(addr, {})
        slot, mint_info = inspect_mint_rpc(rpc_url, t["token_mint"])
        rpc_slot = max(rpc_slot, slot)

        ohlcv = httpx.get(f"{BASE_URL}/onchain/networks/solana/pools/{addr}/ohlcv/second", params={"aggregate": 1, "limit": 5, "include_empty_intervals": "false"}, headers=headers, timeout=25.0).json().get("data", {}).get("attributes", {}).get("ohlcv_list", [])
        candle_age = (captured_at - int(ohlcv[0][0])) if ohlcv else None
        trades_raw = httpx.get(f"{BASE_URL}/onchain/networks/solana/pools/{addr}/trades/range", params={"from": captured_at - 3600, "to": captured_at, "include_anomalous": "true"}, headers=headers, timeout=25.0).json().get("data", [])
        anom = sum(1 for x in trades_raw if x["attributes"].get("is_anomalous"))

        pool_ctx = {
            "pool_address": addr, "pair_name": attrs.get("name", addr[:8]), "label": t["label"],
            "reserve_usd": float(attrs.get("reserve_in_usd") or 0),
            "vol_24h_usd": float((attrs.get("volume_usd") or {}).get("h24") or 0),
            "trades_1h_total": len(trades_raw), "trades_1h_anomalous": anom,
            "candle_age_sec": candle_age,
        }
        decision = evaluate_agent_swap(pool_ctx, mint_info, trade_size_usd=t["test_trade_usd"])
        traces.append({"pool": pool_ctx, "mint_info": mint_info, "engine_result": decision})

    snapshot = {
        "captured_at": captured_at, "captured_at_iso": datetime.fromtimestamp(captured_at, tz=timezone.utc).isoformat(),
        "rpc_slot": rpc_slot, "megafilter_thin_candidates": len(mega),
        "traces": traces,
        "attribution": "Powered by CoinGecko API (Analyst Plan) + Solana Mainnet RPC",
    }
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE IF NOT EXISTS snapshots (captured_at INTEGER PRIMARY KEY, rpc_slot INTEGER, payload_json TEXT)")
    conn.execute("INSERT OR REPLACE INTO snapshots VALUES (?, ?, ?)", (captured_at, rpc_slot, json.dumps(snapshot)))
    conn.commit(); conn.close()
    Path(out_json).parent.mkdir(parents=True, exist_ok=True)
    Path(out_json).write_text(json.dumps(snapshot, indent=2))
    return snapshot

if __name__ == "__main__":
    s = collect_snapshot()
    print(f"Captured {s['captured_at_iso']} | RPC slot {s['rpc_slot']} | Traces={len(s['traces'])}")
    for tr in s["traces"]:
        er = tr["engine_result"]
        print(f"  - {er['pair_name']:14s} | ${er['trade_size_usd']:>8s} | {er['decision']:21s} | cost={er['effective_cost_bps']} bps")
