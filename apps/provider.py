import json
from pathlib import Path

from fastapi import FastAPI

provider = FastAPI()
fixture = json.loads(Path("tests/fixtures/refund/demo.json").read_text())


@provider.post("/refund")
def refund():
    return fixture["claims"]
