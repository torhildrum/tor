import json
import os
import urllib.error
import urllib.parse
import urllib.request


class PortfolioAPIClient:
    def __init__(self, base_url=None, token=None):
        self.base_url = (base_url or os.getenv("PORTFOLIO_API_BASE_URL", "http://127.0.0.1:8000/api/v1")).rstrip("/")
        self.token = token

    def _request(self, method, path, data=None):
        body = None if data is None else json.dumps(data).encode("utf-8")
        req = urllib.request.Request(self.base_url + path, data=body, method=method)
        if body is not None:
            req.add_header("Content-Type", "application/json")
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")

        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                text = resp.read().decode("utf-8")
                return resp.status, json.loads(text) if text else None
        except urllib.error.HTTPError as exc:
            text = exc.read().decode("utf-8", "ignore")
            try:
                payload = json.loads(text)
            except Exception:
                payload = {"detail": text}
            raise RuntimeError(payload) from exc
        except Exception as exc:
            raise RuntimeError(str(exc)) from exc

    def signup(self, email, password):
        status, payload = self._request("POST", "/auth/signup", {"email": email, "password": password})
        return status, payload

    def login(self, email, password):
        status, payload = self._request("POST", f"/auth/login?email={urllib.parse.quote(email)}&password={urllib.parse.quote(password)}")
        return status, payload

    def list_portfolios(self):
        status, payload = self._request("GET", "/portfolios")
        return status, payload

    def create_portfolio(self, name, description="", benchmark_ticker="^GSPC"):
        status, payload = self._request(
            "POST",
            "/portfolios",
            {"name": name, "description": description, "benchmark_ticker": benchmark_ticker},
        )
        return status, payload

    def list_holdings(self, portfolio_id):
        status, payload = self._request("GET", f"/portfolios/{portfolio_id}/holdings")
        return status, payload

    def create_holding(self, portfolio_id, holding):
        status, payload = self._request("POST", f"/portfolios/{portfolio_id}/holdings", holding)
        return status, payload

    def update_holding(self, portfolio_id, holding_id, update_data):
        status, payload = self._request("PUT", f"/portfolios/{portfolio_id}/holdings/{holding_id}", update_data)
        return status, payload

    def delete_holding(self, portfolio_id, holding_id):
        status, payload = self._request("DELETE", f"/portfolios/{portfolio_id}/holdings/{holding_id}")
        return status, payload

    def update_portfolio(self, portfolio_id, update_data):
        status, payload = self._request("PUT", f"/portfolios/{portfolio_id}", update_data)
        return status, payload

    def delete_portfolio(self, portfolio_id):
        status, payload = self._request("DELETE", f"/portfolios/{portfolio_id}")
        return status, payload

    def get_portfolio_allocation(self, portfolio_id):
        status, payload = self._request("GET", f"/portfolios/{portfolio_id}/allocation")
        return status, payload

    def get_portfolio_performance(self, portfolio_id, period="6mo"):
        status, payload = self._request("GET", f"/portfolios/{portfolio_id}/performance?period={urllib.parse.quote(period)}")
        return status, payload
