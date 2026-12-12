"""Quand vérifier le dossier Entree.

  - à l'ouverture du PC : après un démarrage (arrêt classique, l'application est lancée
    à l'ouverture de session) ET après une sortie de veille ou de veille prolongée ;
  - une fois par jour à l'heure choisie, si le PC est allumé (réglage facultatif) ;
  - à la demande (menu de l'icône).

Dans les deux cas d'ouverture, on attend quelques minutes : le Wi-Fi doit se reconnecter
et Syncthing doit recopier les photos arrivées sur le téléphone pendant l'absence.

La sortie de veille est détectée par un saut de l'horloge : l'application consulte
l'heure toutes les 30 secondes ; si plusieurs minutes se sont écoulées d'un coup,
c'est que le PC dormait. Cela fonctionne pour la veille et la veille prolongée, sans
dépendre d'une API Windows.
"""

from __future__ import annotations

from datetime import datetime, timedelta

PAS_SECONDES = 30          # fréquence de consultation de l'horloge
SAUT_VEILLE = 180          # au-delà de 3 min d'écart entre deux consultations : sortie de veille


def prochaine_echeance(heure: str, maintenant: datetime) -> datetime:
    """Prochaine vérification à l'heure « HH:MM » (aujourd'hui si elle n'est pas passée, sinon demain)."""
    h, m = (int(x) for x in heure.split(":"))
    echeance = maintenant.replace(hour=h, minute=m, second=0, microsecond=0)
    return echeance if echeance > maintenant else echeance + timedelta(days=1)


class Planificateur:
    def __init__(self, maintenant: datetime, *, delai_ouverture_min: int, heure_quotidienne: str = "",
                 au_demarrage: bool = True):
        self.delai = timedelta(minutes=delai_ouverture_min)
        self.heure = heure_quotidienne
        self.precedent = maintenant
        self.ouverture = maintenant + self.delai if au_demarrage else None
        self.echeance = prochaine_echeance(self.heure, maintenant) if self.heure else None
        self.motif = ""
        self.motif_ouverture = "ouverture"

    def doit_verifier(self, maintenant: datetime) -> bool:
        """À appeler toutes les PAS_SECONDES. Renvoie True s'il faut vérifier maintenant
        (le motif est dans self.motif : « ouverture », « reprise », « quotidienne »)."""
        ecart = (maintenant - self.precedent).total_seconds()
        self.precedent = maintenant
        if ecart > SAUT_VEILLE:
            # Sortie de veille : vérification après le délai de reconnexion. L'heure
            # quotidienne passée pendant le sommeil est couverte par cette vérification.
            self.ouverture = maintenant + self.delai
            self.motif_ouverture = "reprise"
            if self.heure:
                self.echeance = prochaine_echeance(self.heure, maintenant)
            return False
        if self.ouverture and maintenant >= self.ouverture:
            self.ouverture = None
            self.motif = self.motif_ouverture
            self.motif_ouverture = "ouverture"
            if self.heure and self.echeance - maintenant < timedelta(minutes=30):
                self.echeance = prochaine_echeance(self.heure, self.echeance)   # pas deux fois de suite
            return True
        if self.echeance and maintenant >= self.echeance:
            self.echeance = prochaine_echeance(self.heure, maintenant)
            self.motif = "quotidienne"
            return True
        return False
