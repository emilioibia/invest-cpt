"""HMAC-SHA256 signed Binance Spot REST API client (Live & Testnet).

Supports exact Decimal formatting, Spot Market orders, SELL OCO (LIMIT_MAKER +
STOP_LOSS_LIMIT), exchange filters, dust-to-BNB conversion, and API permission
auditing (flagging dangerous withdrawal permissions).
"""

from __future__ import annotations

from decimal import Decimal
import hashlib
import hmac
import time
from typing import Any, Sequence
from urllib.parse import urlencode

import httpx

from app.config import get_settings
from app.trading.precision import format_decimal, to_decimal


class BinanceAPIError(Exception):
    """Raised when Binance REST API returns an HTTP or API-level error."""

    def __init__(
        self,
        message: str,
        status_code: int = 502,
        error_code: int | None = None,
        payload: Any = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
        self.payload = payload


class BinanceSpotClient:
    """Real HMAC-SHA256 signed Binance Spot REST client using ``httpx``."""

    def __init__(
        self,
        api_key: str,
        api_secret: str,
        mode: str = "testnet",
        timeout: float = 10.0,
        recv_window: int = 5000,
        http_client: httpx.Client | None = None,
    ) -> None:
        if mode not in ("testnet", "live"):
            raise ValueError("mode deve ser 'testnet' ou 'live'.")
        settings = get_settings()
        self.api_key = api_key.strip()
        self.api_secret = api_secret.strip()
        self.mode = mode
        self.recv_window = recv_window
        self.base_url = (
            settings.binance_base_url if mode == "live" else settings.binance_testnet_url
        ).rstrip("/")
        self.timeout = timeout
        self._external_client = http_client

    def _sign_query(self, params: list[tuple[str, str]]) -> str:
        """Append timestamp/recvWindow and sign exact query string with HMAC-SHA256."""
        signed_params = list(params)
        signed_params.append(("recvWindow", str(self.recv_window)))
        signed_params.append(("timestamp", str(int(time.time() * 1000))))
        query_string = urlencode(signed_params, doseq=True)
        signature = hmac.new(
            self.api_secret.encode("utf-8"),
            query_string.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return f"{query_string}&signature={signature}"

    def _request(
        self,
        method: str,
        path: str,
        params: Sequence[tuple[str, str]] | dict[str, Any] | None = None,
        signed: bool = False,
    ) -> Any:
        param_pairs: list[tuple[str, str]] = []
        if isinstance(params, dict):
            for k, v in params.items():
                if v is None:
                    continue
                if isinstance(v, (list, tuple)):
                    for item in v:
                        param_pairs.append((str(k), str(item)))
                else:
                    param_pairs.append((str(k), str(v)))
        elif params:
            param_pairs = [(str(k), str(v)) for k, v in params]

        headers: dict[str, str] = {"Accept": "application/json"}
        if signed or self.api_key:
            headers["X-MBX-APIKEY"] = self.api_key

        if signed:
            if not self.api_key or not self.api_secret:
                raise BinanceAPIError(
                    "Chaves API da Binance não configuradas para chamada autenticada.",
                    status_code=400,
                )
            query = self._sign_query(param_pairs)
        else:
            query = urlencode(param_pairs, doseq=True)

        url = f"{self.base_url}{path}"
        if query:
            url = f"{url}?{query}"

        def _execute(client: httpx.Client) -> httpx.Response:
            return client.request(method=method.upper(), url=url, headers=headers)

        try:
            if self._external_client is not None:
                resp = _execute(self._external_client)
            else:
                with httpx.Client(timeout=self.timeout) as client:
                    resp = _execute(client)
        except httpx.HTTPError as exc:
            raise BinanceAPIError(
                f"Falha de comunicação com a Binance ({self.mode}): {exc}",
                status_code=502,
            ) from exc

        try:
            data = resp.json()
        except ValueError:
            data = {"raw": resp.text}

        if resp.status_code >= 400:
            err_code = data.get("code") if isinstance(data, dict) else None
            err_msg = (
                data.get("msg") if isinstance(data, dict) and data.get("msg") else resp.text
            )
            raise BinanceAPIError(
                f"Erro Binance API [{err_code or resp.status_code}]: {err_msg}",
                status_code=resp.status_code,
                error_code=err_code,
                payload=data,
            )

        return data

    def get_exchange_filters(self, symbol: str) -> dict[str, Any]:
        """Fetch LOT_SIZE, PRICE_FILTER, and NOTIONAL rules from /api/v3/exchangeInfo."""
        sym = symbol.upper().strip()
        data = self._request("GET", "/api/v3/exchangeInfo", params={"symbol": sym}, signed=False)
        symbols = data.get("symbols") or []
        if not symbols:
            raise BinanceAPIError(f"Símbolo {sym} não encontrado no exchangeInfo da Binance.", status_code=404)

        info = symbols[0]
        filters_by_type = {f.get("filterType"): f for f in info.get("filters", [])}

        lot_size = filters_by_type.get("LOT_SIZE", {})
        price_filter = filters_by_type.get("PRICE_FILTER", {})
        notional = filters_by_type.get("NOTIONAL") or filters_by_type.get("MIN_NOTIONAL") or {}

        return {
            "symbol": info.get("symbol", sym),
            "base_asset": info.get("baseAsset", sym.removesuffix("USDT")),
            "quote_asset": info.get("quoteAsset", "USDT"),
            "status": info.get("status", "TRADING"),
            "step_size": Decimal(str(lot_size.get("stepSize", "0.0001"))),
            "min_qty": Decimal(str(lot_size.get("minQty", "0.0001"))),
            "max_qty": Decimal(str(lot_size.get("maxQty", "100000000"))),
            "tick_size": Decimal(str(price_filter.get("tickSize", "0.0001"))),
            "min_price": Decimal(str(price_filter.get("minPrice", "0.00000001"))),
            "max_price": Decimal(str(price_filter.get("maxPrice", "100000000"))),
            "min_notional": Decimal(str(notional.get("minNotional", "5.0"))),
        }

    def get_symbol_price(self, symbol: str) -> Decimal:
        """Fetch latest spot price for ``symbol``."""
        sym = symbol.upper().strip()
        data = self._request("GET", "/api/v3/ticker/price", params={"symbol": sym}, signed=False)
        return Decimal(str(data["price"]))

    def place_market_buy(
        self,
        symbol: str,
        quote_order_qty: Decimal,
        client_order_id: str,
    ) -> dict[str, Any]:
        """Place a Spot MARKET BUY order using exact quoteOrderQty (USDT)."""
        qty_dec = to_decimal(quote_order_qty)
        params = {
            "symbol": symbol.upper().strip(),
            "side": "BUY",
            "type": "MARKET",
            "quoteOrderQty": format_decimal(qty_dec),
            "newClientOrderId": client_order_id,
            "newOrderRespType": "FULL",
        }
        return self._request("POST", "/api/v3/order", params=params, signed=True)

    def get_account_balances(self, include_zero: bool = False) -> list[dict[str, Any]]:
        """Fetch Spot account balances from GET /api/v3/account."""
        data = self._request("GET", "/api/v3/account", signed=True)
        balances: list[dict[str, Any]] = []
        for item in data.get("balances", []):
            free = Decimal(str(item.get("free", "0")))
            locked = Decimal(str(item.get("locked", "0")))
            if include_zero or free > 0 or locked > 0:
                balances.append(
                    {
                        "asset": str(item.get("asset", "")).upper(),
                        "free": free,
                        "locked": locked,
                    }
                )
        return balances

    def place_sell_oco(
        self,
        symbol: str,
        quantity: Decimal,
        above_price: Decimal,
        below_stop_price: Decimal,
        below_price: Decimal,
        list_client_order_id: str,
    ) -> dict[str, Any]:
        """Place a Binance Spot SELL OCO order via POST /api/v3/orderList/oco.

        Uses the exact Binance Spot v3 orderList/oco schema:
          - side="SELL"
          - aboveType="LIMIT_MAKER"      (Take Profit)
          - abovePrice                   (TP target)
          - belowType="STOP_LOSS_LIMIT"  (Stop Loss)
          - belowStopPrice               (SL trigger)
          - belowPrice                   (SL limit, 0.5% below trigger)
          - belowTimeInForce="GTC"
        """
        params = {
            "symbol": symbol.upper().strip(),
            "side": "SELL",
            "quantity": format_decimal(to_decimal(quantity)),
            "aboveType": "LIMIT_MAKER",
            "abovePrice": format_decimal(to_decimal(above_price)),
            "belowType": "STOP_LOSS_LIMIT",
            "belowStopPrice": format_decimal(to_decimal(below_stop_price)),
            "belowPrice": format_decimal(to_decimal(below_price)),
            "belowTimeInForce": "GTC",
            "listClientOrderId": list_client_order_id,
        }
        return self._request("POST", "/api/v3/orderList/oco", params=params, signed=True)

    def cancel_order_list(self, symbol: str, order_list_id: str | int) -> dict[str, Any]:
        """Cancel an active OCO order list via DELETE /api/v3/orderList."""
        params = {
            "symbol": symbol.upper().strip(),
            "orderListId": str(order_list_id),
        }
        return self._request("DELETE", "/api/v3/orderList", params=params, signed=True)

    def get_order_list(self, order_list_id: str | int) -> dict[str, Any]:
        """Query an OCO order list status via GET /api/v3/orderList."""
        return self._request(
            "GET",
            "/api/v3/orderList",
            params={"orderListId": str(order_list_id)},
            signed=True,
        )

    def get_order(self, symbol: str, order_id: str | int) -> dict[str, Any]:
        """Query an individual spot order via GET /api/v3/order."""
        return self._request(
            "GET",
            "/api/v3/order",
            params={"symbol": symbol.upper().strip(), "orderId": str(order_id)},
            signed=True,
        )

    def place_market_sell(
        self,
        symbol: str,
        quantity: Decimal,
        client_order_id: str,
    ) -> dict[str, Any]:
        """Place a Spot MARKET SELL order via POST /api/v3/order."""
        params = {
            "symbol": symbol.upper().strip(),
            "side": "SELL",
            "type": "MARKET",
            "quantity": format_decimal(to_decimal(quantity)),
            "newClientOrderId": client_order_id,
            "newOrderRespType": "FULL",
        }
        return self._request("POST", "/api/v3/order", params=params, signed=True)

    def convert_dust_to_bnb(self, assets: Sequence[str]) -> dict[str, Any]:
        """Convert small spot balances (dust) to BNB via POST /sapi/v1/asset/dust."""
        cleaned = [a.strip().upper() for a in assets if a and a.strip()]
        if not cleaned:
            raise BinanceAPIError("Informe ao menos um ativo para conversão de poeira em BNB.", status_code=400)
        params = [("asset", asset) for asset in cleaned]
        return self._request("POST", "/sapi/v1/asset/dust", params=params, signed=True)

    def check_api_permissions(self) -> dict[str, Any]:
        """Audit API key restrictions via GET /sapi/v1/account/apiRestrictions.

        Explicitly flags if ``enableWithdrawals`` is True (critical security risk).
        """
        data = self._request("GET", "/sapi/v1/account/apiRestrictions", signed=True)
        withdrawals_enabled = bool(data.get("enableWithdrawals", False))
        spot_enabled = bool(data.get("enableSpotAndMarginTrading", False))
        ip_restrict = bool(data.get("ipRestrict", False))

        warning: str | None = None
        if withdrawals_enabled:
            warning = (
                "PERIGO CRÍTICO: Esta API Key possui permissão de SAQUE (enableWithdrawals=True). "
                "Desative imediatamente 'Enable Withdrawals' na Binance — a Clean B Invest nunca precisa de saque."
            )

        return {
            "spot_trading_enabled": spot_enabled,
            "enable_withdrawals": withdrawals_enabled,
            "withdrawals_danger_flagged": withdrawals_enabled,
            "ip_restrict": ip_restrict,
            "is_safe_for_clean_b": (not withdrawals_enabled) and spot_enabled,
            "security_warning": warning,
            "raw": data,
        }
