import sys
import os
import asyncio
import ta
import datetime

# Path Hack pour AWS
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '../../')))

from utilities.kraken_perp import PerpKraken
from secret import ACCOUNTS

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

async def main():
    print(f"--- Execution {datetime.datetime.now()} ---")
    
    # CONFIG KRAKEN
    account = ACCOUNTS["kraken1"]
    leverage = 3
    tf = "1h"
    sl = 0.32
    
    # PARAMETRES OPTIMISES (Mêmes que Binance/Bitget)
    # Kraken utilise souvent BTC/USD:USD
    params = {
        "BTC/USD:USD": {"ma": 4, "env": [0.070, 0.110, 0.120, 0.150, 0.200], "size": 0.1, "sides": ["long", "short"]},
        "ETH/USD:USD": {"ma": 2, "env": [0.090, 0.140, 0.200], "size": 0.1, "sides": ["long", "short"]},
        "ADA/USD:USD": {"ma": 4, "env": [0.020, 0.080, 0.090], "size": 0.1, "sides": ["long", "short"]},
        "AVAX/USD:USD": {"ma": 3, "env": [0.050, 0.060, 0.070, 0.200, 0.250], "size": 0.1, "sides": ["long", "short"]},
        # ... (On peut ajouter les autres si Kraken les supporte en Futures)
    }
    
    exchange = PerpKraken(account["public_api"], account["secret_api"])
    await exchange.load_markets()
    
    # Vérification des symboles disponibles sur Kraken
    valid_pairs = []
    for p in params.keys():
        if p in exchange.market:
            valid_pairs.append(p)
        else:
            print(f"⚠️ Paire {p} introuvable sur Kraken Futures. Ignorée.")
    
    # 1. SETUP
    print(f"Setup Leverage ({leverage}x)...")
    await asyncio.gather(*[exchange.set_leverage(p, leverage) for p in valid_pairs])
    
    # 2. DATA
    print("Fetching Data...")
    dfs = await asyncio.gather(*[exchange.get_last_ohlcv(p, tf, 100) for p in valid_pairs])
    df_map = dict(zip(valid_pairs, dfs))
    
    # 3. INDICATORS
    for p, df in df_map.items():
        ma_win = params[p]["ma"]
        df["ma"] = ta.trend.sma_indicator(df["close"], window=ma_win)
        
        for i, e in enumerate(params[p]["env"]):
            idx = i+1
            df[f"up_{idx}"] = df["ma"] * (1 + e)
            df[f"dn_{idx}"] = df["ma"] * (1 - e)
            
    # 4. BALANCE
    bal = await exchange.get_balance()
    print(f"Balance: {bal.total:.2f} USD (Free: {bal.free:.2f})")
    
    if bal.total < 10:
        print("❌ Balance trop faible (< 10$). Arrêt.")
        await exchange.close()
        return

    # 5. RESET ORDERS
    print("Canceling all open orders...")
    await asyncio.gather(*[exchange.cancel_all_orders(p) for p in valid_pairs])
    
    # 6. MANAGE POSITIONS
    positions = await exchange.get_open_positions(valid_pairs)
    tasks = []
    
    for pos in positions:
        print(f"Active Position: {pos.pair} {pos.side} ({pos.usd_size}$)")
        last_row = df_map[pos.pair].iloc[-1]
        
        # TP (Limit Reduce) - Kraken gère bien le reduceOnly
        tp_side = "sell" if pos.side == "long" else "buy"
        tasks.append(exchange.place_order(pos.pair, tp_side, last_row["ma"], pos.size, "limit", reduce=True))
        
        # SL (Stop Market Reduce)
        sl_px = pos.entry_price * (1 - sl) if pos.side == "long" else pos.entry_price * (1 + sl)
        sl_px = exchange.price_to_precision(pos.pair, sl_px)
        tasks.append(exchange.place_trigger_order(pos.pair, tp_side, sl_px, pos.size, type="stop", reduce=True))
        
        # DCA LAYERS
        conf = params[pos.pair]
        total_env = len(conf["env"])
        base_alloc = (conf["size"] * bal.total * leverage) / total_env
        current_layer = min(int(round(pos.usd_size / base_alloc)), total_env)
        
        for i in range(current_layer, total_env):
            idx = i + 1
            if pos.side == "long":
                px = last_row[f"dn_{idx}"]
                sz = base_alloc / px
                tasks.append(exchange.place_order(pos.pair, "buy", px, sz, "limit"))
            else:
                px = last_row[f"up_{idx}"]
                sz = base_alloc / px
                tasks.append(exchange.place_order(pos.pair, "sell", px, sz, "limit"))

    # 7. NEW ENTRIES
    pos_pairs = [p.pair for p in positions]
    free_pairs = [p for p in valid_pairs if p not in pos_pairs]
    
    for p in free_pairs:
        conf = params[p]
        last_row = df_map[p].iloc[-1]
        total_env = len(conf["env"])
        base_alloc = (conf["size"] * bal.total * leverage) / total_env
        
        # Kraken minimum order size check (often around 1-10$)
        if base_alloc < 5:
            print(f"⚠️ Taille d'ordre trop petite pour {p} ({base_alloc:.2f}$). Augmentez votre capital.")
            continue
            
        for i in range(total_env):
            idx = i + 1
            if "long" in conf["sides"]:
                px = last_row[f"dn_{idx}"]
                sz = base_alloc / px
                tasks.append(exchange.place_order(p, "buy", px, sz, "limit"))
            if "short" in conf["sides"]:
                px = last_row[f"up_{idx}"]
                sz = base_alloc / px
                tasks.append(exchange.place_order(p, "sell", px, sz, "limit"))
                
    if tasks:
        print(f"Placing {len(tasks)} orders...")
        await asyncio.gather(*tasks)
    
    await exchange.close()
    print("Done.")

if __name__ == "__main__":
    asyncio.run(main())
