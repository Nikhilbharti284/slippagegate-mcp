# SlippageGate MCP — Pre-Trade Execution & Token-2022 Guardrail for Solana AI Agents

**SlippageGate MCP** is a runnable Python **FastMCP server** and deterministic pre-trade safety engine that protects Solana trading agents from thin-liquidity slippage blowups, anomalous wash volume, and Token-2022 hidden transfer fees/authorities.

- **Live Zero-Key Agent Replay & Simulator:** https://nikhilbharti284.github.io/slippagegate-mcp/
- **Hackathon Track:** AI Agents (CoinGecko API × Superteam *Long Tail* Solana Hackathon, Dec 2026)

## How CoinGecko API is used
All calls run against `https://pro-api.coingecko.com/api/v3` via `src/slippagegate/collector.py` and `src/slippagegate/mcp_server.py`:
1. **`GET /onchain/pools/megafilter?networks=solana`** — Discovers thin long-tail Solana pools where flat `$500–$1,000` agent swaps fail.
2. **`GET /onchain/networks/solana/tokens/{mint}/pools` & `/pools/multi/{addresses}`** — Retrieves live pool reserve liquidity and 24h volume.
3. **`GET /onchain/networks/solana/pools/{pool}/ohlcv/second?aggregate=1&include_empty_intervals=false`** — Verifies 1-second candle freshness without fabricating empty intervals.
4. **`GET /onchain/networks/solana/pools/{pool}/trades/range?include_anomalous=true`** — Detects anomalous print concentration before an agent signs a swap.

*Data Attribution: Powered by [CoinGecko API](https://www.coingecko.com/en/api).*

## How Solana is used
All verification runs read-only against Solana Mainnet RPC (`src/slippagegate/collector.py`):
- **`getAccountInfo` (`jsonParsed`)** inspects SPL & Token-2022 mints for `mintAuthority`, `freezeAuthority`, `transferFeeConfig`, `permanentDelegate`, and `pausableConfig`.

## Quickstart & MCP Server
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Add COINGECKO_API_KEY in .env (never commit .env)
PYTHONPATH=src pytest -v
PYTHONPATH=src python3 -m slippagegate.collector
PYTHONPATH=src python3 -m slippagegate.mcp_server
```

## Screenshots
### Live Mainnet Agent Traces
![Traces](docs/screenshots/01-agent-traces.png)

### Interactive Agent Guardrail Simulator
![Simulator](docs/screenshots/02-agent-simulator.png)
