"""Substitute recommendations and price analytics."""
import numpy as np


class SubstitutionEngine:
    def __init__(self, df):
        self.df = df
        self.groups = {k: g.sort_values("unit_price") for k, g in df.groupby("salt_key")}
        self.by_name = dict(zip(df["name"].str.lower(), df["salt_key"]))

    def substitutes(self, name, top=5):
        key = self.by_name.get(name.strip().lower())
        if key is None:
            return None
        g = self.groups[key]
        return g[g["name"].str.lower() != name.strip().lower()].head(top)

    def savings_matrix(self, key):
        """Cell [i, j] = % saved by buying j instead of i."""
        p = self.groups[key]["unit_price"].to_numpy()
        return (p[:, None] - p[None, :]) / p[:, None] * 100

    def average_savings(self):
        values = []
        for g in self.groups.values():
            branded = g[g.brand_type == "branded"]["unit_price"]
            generic = g[g.brand_type == "generic"]["unit_price"]
            if len(branded) and len(generic):
                values.extend((branded - generic.min()) / branded * 100)
        return float(np.mean(values)) if values else 0.0

    def dispersion(self):
        """Coefficient of variation of price per mg, per composition."""
        g = self.df.groupby("salt_key")["price_per_mg"]
        return g.std(ddof=0) / g.mean()
