"""Banques d'exercices, chargées depuis les fichiers YAML de ce dossier :
exercices_cp.yaml (lettres du CP), exercices_transition.yaml (paliers de transition),
exercices_primaire.yaml (primaire, 2AP à 6AP), exercices_1ac.yaml (1AC) et exercices_college.yaml (2AC, 3AC). Leur ordre dans le parcours est donné par agent/parcours.yaml.
Anglais : exercices_anglais_*.yaml (« matiere: anglais »), ordonnés par agent/parcours_anglais.yaml ; leurs
exercices sont marqués « langue: en » (correction anglaise : sans majuscules, ponctuation ni contractions).

Les fichiers YAML sont la seule source : le professeur peut les relire et les corriger directement.
Les explications des leçons viennent de docs/cours/ (outil lire_programme).
"""

from pathlib import Path

import yaml

FICHIERS = [Path(__file__).with_name(n) for n in ("exercices_cp.yaml", "exercices_transition.yaml", "exercices_primaire.yaml", "exercices_1ac.yaml", "exercices_college.yaml")]
FICHIERS += sorted(Path(__file__).parent.glob("exercices_anglais_*.yaml"))

NOTIONS: dict[str, dict] = {}
for _fichier in FICHIERS:
    _donnees = yaml.safe_load(_fichier.read_text(encoding="utf-8"))
    for _n in _donnees["notions"]:
        assert _n["notion"] not in NOTIONS, f"notion en double : {_n['notion']}"
        _matiere = _donnees.get("matiere", "arabe")
        if _matiere == "anglais":
            for _ex in _n["exercices"]:
                _ex.setdefault("langue", "en")
        NOTIONS[_n["notion"]] = {"niveau": _donnees["niveau"], "matiere": _matiere, "exercices": _n["exercices"]}

EXERCICES = {ex["id"]: (notion, ex) for notion, d in NOTIONS.items() for ex in d["exercices"]}
