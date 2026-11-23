"""Horloge injectable : tester les règles et prédictions sans sleep réel."""

from __future__ import annotations

from datetime import datetime, timedelta


class Horloge:
    """Protocole minimal : « maintenant » injectable partout."""

    def maintenant(self) -> datetime:
        raise NotImplementedError


class HorlogeReelle(Horloge):
    def maintenant(self) -> datetime:
        # Temps propre Phase 8 : passe par core/horloge (SINDIA_NOW substituable)
        from core.horloge import maintenant

        return maintenant()


class HorlogeFigee(Horloge):
    """Horloge de test : figée, avançable à la main (avance(minutes=…))."""

    def __init__(self, instant: datetime):
        self.instant = instant

    def maintenant(self) -> datetime:
        return self.instant

    def avance(self, **delta) -> datetime:
        self.instant += timedelta(**delta)
        return self.instant
