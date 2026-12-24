import json
import os
import urllib.parse
import urllib.request

def query(sql, rows=None):
    url = os.environ.get("CLICKHOUSE_URL", "http://127.0.0.1:" + os.environ.get("CLICKHOUSE_HTTP_PORT", "8123"))
    params = urllib.parse.urlencode({"database":os.environ.get("CLICKHOUSE_DB","traffic"),"query":sql})
    data = b"" if rows is None else "\n".join(json.dumps(row) for row in rows).encode()
    request = urllib.request.Request(url+"/?"+params,data=data,headers={
        "X-ClickHouse-User":os.environ.get("CLICKHOUSE_USER","traffic"),
        "X-ClickHouse-Key":os.environ.get("CLICKHOUSE_PASSWORD","")})
    with urllib.request.urlopen(request,timeout=30) as response:
        return response.read().decode()

def init_schema(path):
    for statement in path.read_text(encoding="utf-8-sig").split(";"):
        if statement.strip():
            query(statement.strip())

def insert(table, rows):
    if rows:
        query(f"INSERT INTO {table} FORMAT JSONEachRow", rows)

