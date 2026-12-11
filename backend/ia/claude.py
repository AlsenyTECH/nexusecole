"""
Accès au modèle Claude (API Anthropic). Règles de la maison :
- aucune donnée nominative n'est envoyée sans nécessité : les élèves sont pseudonymisés (E1, E2…) ;
- l'école peut couper l'IA, et chaque appel est compté contre un quota mensuel ;
- sans clé ANTHROPIC_API_KEY, ou IA coupée, les fonctions gardent leur version par règles.
"""
import json
import logging
import os

from django.utils import timezone

from .models import ReglagesIA, UsageIA

log = logging.getLogger(__name__)
MODELE = os.environ.get("IA_MODELE", "claude-opus-5-5")


class IAIndisponible(Exception):
    pass


def configuree():
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def consommation_du_mois():
    debut = timezone.localdate().replace(day=1)
    from django.db.models import Sum
    t = UsageIA.objects.filter(le__date__gte=debut).aggregate(e=Sum("entree"), s=Sum("sortie"))
    return (t["e"] or 0) + (t["s"] or 0)


def etat():
    r = ReglagesIA.actuels()
    return {"configuree": configuree(), "active": r.active, "disponible": configuree() and r.active,
            "quota_mensuel": r.quota_mensuel, "consomme": consommation_du_mois(), "modele": MODELE}


def disponible():
    return configuree() and ReglagesIA.actuels().active


def _verifier_quota():
    r = ReglagesIA.actuels()
    if not configuree():
        raise IAIndisponible("L'assistant IA n'est pas configuré sur ce serveur.")
    if not r.active:
        raise IAIndisponible("L'IA est désactivée pour cette école (Établissement → Intelligence artificielle).")
    if consommation_du_mois() >= r.quota_mensuel:
        raise IAIndisponible("Quota mensuel d'IA atteint : il se renouvelle le 1er du mois.")


def _client():
    import anthropic
    return anthropic.Anthropic(timeout=120.0, max_retries=2)


def generer_json(tache, *, systeme, contenu, schema, effort="low", utilisateur=None, max_tokens=16000):
    """Un appel, une réponse JSON conforme à `schema` (sorties structurées). Lève IAIndisponible en cas d'échec."""
    import anthropic

    _verifier_quota()
    try:
        r = _client().beta.messages.create(
            model=MODELE, max_tokens=max_tokens, system=systeme,
            messages=[{"role": "user", "content": contenu}],
            output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        )
    except anthropic.RateLimitError:
        raise IAIndisponible("Le service d'IA est très sollicité : réessayez dans une minute.")
    except anthropic.APIStatusError as e:
        log.warning("IA %s : erreur %s %s", tache, e.status_code, getattr(e, "message", ""))
        raise IAIndisponible("Le service d'IA a renvoyé une erreur : réessayez plus tard.")
    except anthropic.APIConnectionError:
        raise IAIndisponible("Le service d'IA est injoignable depuis le serveur.")
    UsageIA.objects.create(tache=tache, entree=r.usage.input_tokens, sortie=r.usage.output_tokens, utilisateur=utilisateur)
    if r.stop_reason == "refusal":
        raise IAIndisponible("La demande a été déclinée par le modèle.")
    if r.stop_reason == "max_tokens":
        raise IAIndisponible("Réponse trop longue : réduisez la demande (moins d'élèves à la fois).")
    texte = next((b.text for b in r.content if b.type == "text"), "")
    try:
        return json.loads(texte)
    except ValueError:
        raise IAIndisponible("Réponse illisible du service d'IA.")
