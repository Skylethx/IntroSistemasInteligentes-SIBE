import json, sys, pandas as pd
from collections import Counter
df = pd.read_csv(sys.argv[1] if len(sys.argv) > 1 else "results/predicciones.csv", dtype=str).fillna("")
c = Counter()
for s in df["problemas"]:
    for p in json.loads(s or "[]"):
        c[p.split(":")[0] if not p.startswith("api") else p[:80]] += 1
print("origen:", df["origen"].value_counts().to_dict())
print("problemas:", dict(c))
for _, r in df[df["origen"] != "llm"].head(6).iterrows():
    print("-", r["perfil_id"], r["id"], r["problemas"], "|", r["explicacion_llm"][:230])