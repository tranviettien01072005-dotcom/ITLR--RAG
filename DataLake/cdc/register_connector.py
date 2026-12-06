"""Render the approved connector template in memory; never persist or print credentials."""
import json
import os
from pathlib import Path
import sys
from urllib.request import Request, urlopen


def connector_configuration():
    user, password = os.environ.get("MYSQL_CDC_USER"), os.environ.get("MYSQL_CDC_PASSWORD")
    if not user or not password or user.lower() in {"root", "admin"}:
        raise ValueError("Configure a dedicated MYSQL_CDC_USER/PASSWORD with replication grants")
    config = json.loads(Path(__file__).with_name("register-mysql-connector.json").read_text())
    config["config"]["database.user"] = user
    config["config"]["database.password"] = password
    return config


def main():
    config = connector_configuration()
    # PUT is retryable/idempotent for the connector's fixed name.
    base = os.environ.get("DEBEZIUM_URL", "http://127.0.0.1:8083").rstrip("/")
    request = Request(f"{base}/connectors/{config['name']}/config", method="PUT",
                      data=json.dumps(config["config"]).encode(),
                      headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=15) as response:
        if response.status not in (200, 201):
            raise RuntimeError("Connector registration failed")
    print("CDC connector configuration registered")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"CDC registration failed ({type(exc).__name__}); check configuration/service", file=sys.stderr)
        sys.exit(1)
