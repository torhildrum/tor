import json
import urllib.request
import urllib.error
import urllib.parse
import uuid

base = 'http://127.0.0.1:8000/api/v1'

def request(method, path, data=None, headers=None):
    body = None if data is None else json.dumps(data).encode('utf-8')
    req = urllib.request.Request(base + path, data=body, method=method)
    if headers:
        for k, v in headers.items():
            req.add_header(k, v)
    if body is not None:
        req.add_header('Content-Type', 'application/json')
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            text = resp.read().decode('utf-8')
            return resp.status, json.loads(text) if text else None
    except urllib.error.HTTPError as e:
        text = e.read().decode('utf-8', 'ignore')
        return e.code, text

status, health = request('GET', '/health')
print('health', status, health)

email = f'smoke+{uuid.uuid4().hex[:8]}@example.com'
password = 'SmokePass123!'
status, signup = request('POST', '/auth/signup', {'email': email, 'password': password})
print('signup', status, signup)

status, login = request('POST', f'/auth/login?email={urllib.parse.quote(email)}&password={urllib.parse.quote(password)}')
print('login', status, login)

token = login.get('access_token') if isinstance(login, dict) else None
headers = {'Authorization': f'Bearer {token}'} if token else {}

status, portfolios = request('GET', '/portfolios', headers=headers)
print('list_portfolios', status, portfolios)

status, new_portfolio = request('POST', '/portfolios', {'name': 'Smoke Portfolio', 'description': 'created by smoke test', 'benchmark_ticker': '^GSPC'}, headers=headers)
print('create_portfolio', status, new_portfolio)

portfolio_id = new_portfolio.get('id') if isinstance(new_portfolio, dict) else None
if portfolio_id:
    status, holdings = request('GET', f'/portfolios/{portfolio_id}/holdings', headers=headers)
    print('list_holdings', status, holdings)
    status, new_holding = request('POST', f'/portfolios/{portfolio_id}/holdings', {'ticker': 'AAPL', 'shares': 10.5, 'asset_class': 'Equities', 'cost_basis_total': 1000.0, 'cost_basis_per_share': 95.24, 'purchase_date': '2024-01-01'}, headers=headers)
    print('create_holding', status, new_holding)
