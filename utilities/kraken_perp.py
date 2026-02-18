import ccxt.async_support as ccxt
import pandas as pd
from typing import List
from pydantic import BaseModel
import asyncio

class UsdtBalance(BaseModel):
    total: float
    free: float
    used: float

class Order(BaseModel):
    id: str
    pair: str
    type: str
    side: str
    price: float
    size: float
    reduce: bool
    status: str

class Position(BaseModel):
    pair: str
    side: str
    size: float
    usd_size: float
    entry_price: float
    unrealizedPnl: float
    leverage: float

class PerpKraken:
    def __init__(self, public_api=None, secret_api=None):
        self.auth = {
            "apiKey": public_api,
            "secret": secret_api,
            "enableRateLimit": True,
            "options": {"defaultType": "future"}
        }
        # Kraken Futures utilise 'krakenfutures' dans CCXT
        self._session = ccxt.krakenfutures(self.auth)

    async def load_markets(self):
        self.market = await self._session.load_markets()

    async def close(self):
        await self._session.close()

    # Adaptation Kraken: BTC/USD:USD -> BTC/USD:USD
    def ext_pair_to_pair(self, pair):
        return pair # CCXT gère bien les paires Kraken Futures standard

    async def get_balance(self) -> UsdtBalance:
        try:
            bal = await self._session.fetch_balance()
            # Kraken Futures utilise souvent 'USD' ou 'KFEE' comme collatéral
            # On cherche 'USD' (ou le collatéral principal)
            usd = bal.get('USD', {'total': 0.0, 'free': 0.0, 'used': 0.0})
            if usd['total'] == 0:
                 # Parfois c'est 'ZUSD' ou autre
                 usd = bal.get('ZUSD', usd)
            
            return UsdtBalance(
                total=float(usd['total']),
                free=float(usd['free']),
                used=float(usd['used'])
            )
        except Exception as e:
            print(f"Error fetching balance: {e}")
            return UsdtBalance(total=0, free=0, used=0)

    async def get_last_ohlcv(self, pair, timeframe, limit=100) -> pd.DataFrame:
        ohlcv = await self._session.fetch_ohlcv(pair, timeframe, limit=limit)
        df = pd.DataFrame(ohlcv, columns=["date", "open", "high", "low", "close", "volume"])
        df["date"] = pd.to_datetime(df["date"], unit="ms")
        df.set_index("date", inplace=True)
        return df

    async def set_leverage(self, pair, leverage):
        try:
            # Kraken Futures gère le levier par position souvent, mais on peut le set globalement
            await self._session.set_leverage(leverage, pair)
        except: pass

    async def get_open_positions(self, pairs) -> List[Position]:
        raw = await self._session.fetch_positions()
        res = []
        # Kraken retourne souvent une liste, on filtre
        for p in raw:
            symbol = p['symbol']
            if symbol in pairs and float(p['contracts']) > 0:
                res.append(Position(
                    pair=symbol,
                    side=p['side'], # long/short
                    size=float(p['contracts']),
                    usd_size=float(p['notional']),
                    entry_price=float(p['entryPrice']),
                    unrealizedPnl=float(p['unrealizedPnl']),
                    leverage=float(p['leverage'])
                ))
        return res

    async def place_order(self, pair, side, price, size, type="limit", reduce=False):
        params = {}
        if reduce:
            params['reduceOnly'] = True
            
        try:
            return await self._session.create_order(pair, type, side, size, price, params)
        except Exception as e:
            print(f"Order error {pair}: {e}")
            return None
            
    async def place_trigger_order(self, pair, side, trigger_price, size, type="stop", reduce=False):
        # Stop Loss Kraken
        params = {'stopPrice': trigger_price}
        if reduce:
            params['reduceOnly'] = True
            
        try:
            # Type: 'stop' (market if touched) or 'stop_limit'
            # On utilise 'stop' (market) pour la sécurité
            return await self._session.create_order(pair, "stop", side, size, params=params)
        except Exception as e:
            print(f"Trigger error {pair}: {e}")
            return None

    async def cancel_all_orders(self, pair):
        try:
            await self._session.cancel_all_orders(pair)
        except: pass
        
    def price_to_precision(self, pair, price):
        return float(self._session.price_to_precision(pair, price))

    def amount_to_precision(self, pair, amount):
        return float(self._session.amount_to_precision(pair, amount))
