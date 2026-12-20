"""Versioned JSON + CSV snapshots."""
import json
from datetime import datetime
from pathlib import Path
import pandas as pd


class DrugMasterStore:
    def __init__(self, folder="data"):
        self.folder = Path(folder)
        self.folder.mkdir(exist_ok=True)

    def save(self, catalog):
        version = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        records = [m.to_dict() for m in catalog]
        (self.folder / f"master_{version}.json").write_text(json.dumps(records, indent=2))
        pd.DataFrame(records).to_csv(self.folder / f"master_{version}.csv", index=False)
        return version

    def load_latest(self):
        files = sorted(self.folder.glob("master_*.json"))
        if not files:
            raise FileNotFoundError("No snapshot found")
        return pd.DataFrame(json.loads(files[-1].read_text()))
