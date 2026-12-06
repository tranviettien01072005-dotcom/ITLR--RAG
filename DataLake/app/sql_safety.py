"""Conservative SQL boundary for the optional Olist UI; no provider or DB I/O at import."""
import os
import re

MAX_SQL_ROWS = 200
MAX_QUERY_MS = 5000
_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|truncate|replace|grant|revoke|call|"
    r"into|outfile|dumpfile|lock|recursive|information_schema|performance_schema|mysql|sys)\b"
    r"|--|/\*|#|;|@|\\", re.IGNORECASE)
_FUNCTIONS = {"count", "sum", "avg", "min", "max", "coalesce", "ifnull", "nullif",
              "round", "abs", "year", "month", "day", "date", "date_format",
              "lower", "upper", "length", "concat", "as", "in", "exists", "from"}


def readonly_credentials():
    user, password = os.getenv("MYSQL_CHATBOT_USER"), os.getenv("MYSQL_CHATBOT_PASSWORD")
    if not user or not password or user.lower() in {"root", "admin"}:
        raise ValueError("Configure a dedicated MYSQL_CHATBOT_USER/PASSWORD with SELECT-only grants")
    return user, password


def safe_readonly_sql(query):
    text = (query or "").strip().removesuffix(";").strip()
    if not text or len(text) > 4000 or not re.match(r"^(select|with)\b", text, re.IGNORECASE):
        raise ValueError("Only a bounded SELECT query is allowed")
    if _FORBIDDEN.search(text) or '"' in text:
        raise ValueError("SQL contains a forbidden operation")
    # Reject unknown/UDF function calls, including quoted and schema-qualified names.
    # This is a deliberately small SQL subset, backed by a read-only DB transaction.
    code = re.sub(r"'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"", "''", text).replace("`", "")
    if not code.isascii():
        raise ValueError("Reporting identifiers must be ASCII; use single-quoted text literals")
    functions = re.findall(r"([A-Za-z_][A-Za-z0-9_.]*)\s*\(", code)
    if any(name.lower() not in _FUNCTIONS for name in functions):
        raise ValueError("SQL function is outside the reporting allowlist")
    # An inner LIMIT or an oversized supplied LIMIT cannot bypass the outer cap.
    return f"SELECT * FROM ({text}) AS itlr_result LIMIT {MAX_SQL_ROWS}"


def execute_readonly(engine, query):
    sql = safe_readonly_sql(query)
    connection = engine.raw_connection()
    cursor = None
    try:
        cursor = connection.cursor()
        cursor.execute("SET SESSION MAX_EXECUTION_TIME = %s", (MAX_QUERY_MS,))
        cursor.execute("START TRANSACTION READ ONLY")
        cursor.execute(sql)
        return cursor.fetchmany(MAX_SQL_ROWS)
    finally:
        try:
            connection.rollback()
        finally:
            try:
                if cursor is not None:
                    cursor.close()
            finally:
                connection.close()
