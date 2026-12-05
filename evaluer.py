import json
import time
from pathlib import Path

from services.extraction_service import extraire

DOSSIER = Path("data/mocks/variantes")
CHAMPS = [
    "budget_estime", "devise", "delai_valeur", "delai_unite",
    "caution_provisoire", "caution_definitive_pourcentage", "caution_definitive_montant",
]


def main():
    total = {c: [0, 0] for c in CHAMPS}
    for md in sorted(DOSSIER.glob("*.md")):
        chemin_attendu = md.with_suffix(".attendu.json")
        if not chemin_attendu.exists():
            continue
        attendu = json.loads(chemin_attendu.read_text(encoding="utf-8-sig"))
        debut = time.time()
        try:
            obtenu = extraire(md.read_text(encoding="utf-8-sig")).model_dump()
        except Exception as e:
            print(f"\n{md.name} : ERREUR {e}")
            for c in CHAMPS:
                total[c][1] += 1
            continue
        print(f"\n{md.name} ({time.time() - debut:.0f} s)")
        for c in CHAMPS:
            ok = obtenu.get(c) == attendu.get(c)
            total[c][0] += ok
            total[c][1] += 1
            if not ok:
                print(f"   X {c} : attendu={attendu.get(c)!r} obtenu={obtenu.get(c)!r}")

    print("\nExactitude par champ")
    for c, (ok, n) in total.items():
        print(f"  {c:34s} {ok}/{n}")


if __name__ == "__main__":
    main()
