"""
Fournisseurs d'envoi. Sans clé configurée, les messages restent dans la boîte d'envoi (statut « simulé ») :
l'école les envoie d'un clic depuis WhatsApp (lien wa.me pré-rempli). Avec des clés :

- WhatsApp Cloud API (Meta) : WHATSAPP_TOKEN, WHATSAPP_PHONE_ID. Hors de la fenêtre de 24 h, Meta exige un modèle
  de message approuvé : WHATSAPP_MODELE (nom du modèle à un paramètre {{1}} = le texte) ; sinon texte libre.
- SMS par passerelle HTTP générique (Orange SMS API, Twilio, un agrégateur local…) : SMS_URL, SMS_TOKEN, SMS_EXPEDITEUR.
  Corps JSON {"to", "from", "text"} avec l'en-tête Authorization: Bearer.
"""
import json
import os
import urllib.request


class Echec(Exception):
    pass


def numero_international(telephone, indicatif="221", chiffres=9):
    n = "".join(c for c in telephone if c.isdigit())
    if n.startswith("00"):
        n = n[2:]
    elif len(n) == chiffres:
        n = f"{indicatif}{n}"
    return n


def _post(url, corps, entetes):
    req = urllib.request.Request(url, data=json.dumps(corps).encode(), headers={"Content-Type": "application/json", **entetes})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raise Echec(f"{e.code} : {e.read()[:200].decode(errors='ignore')}")
    except (urllib.error.URLError, TimeoutError) as e:
        raise Echec(str(e))


class WhatsAppCloud:
    nom = "whatsapp"

    @staticmethod
    def disponible():
        return bool(os.environ.get("WHATSAPP_TOKEN") and os.environ.get("WHATSAPP_PHONE_ID"))

    @staticmethod
    def envoyer(numero, texte):
        url = f"https://graph.facebook.com/v21.0/{os.environ['WHATSAPP_PHONE_ID']}/messages"
        modele = os.environ.get("WHATSAPP_MODELE")
        if modele:
            corps = {"messaging_product": "whatsapp", "to": numero, "type": "template",
                     "template": {"name": modele, "language": {"code": os.environ.get("WHATSAPP_LANGUE", "fr")},
                                  "components": [{"type": "body", "parameters": [{"type": "text", "text": texte[:1000]}]}]}}
        else:
            corps = {"messaging_product": "whatsapp", "to": numero, "type": "text", "text": {"body": texte[:4000]}}
        r = _post(url, corps, {"Authorization": f"Bearer {os.environ['WHATSAPP_TOKEN']}"})
        return (r.get("messages") or [{}])[0].get("id", "")


class PasserelleSMS:
    nom = "sms"

    @staticmethod
    def disponible():
        return bool(os.environ.get("SMS_URL") and os.environ.get("SMS_TOKEN"))

    @staticmethod
    def envoyer(numero, texte):
        r = _post(os.environ["SMS_URL"], {"to": f"+{numero}", "from": os.environ.get("SMS_EXPEDITEUR", "NexusEcole"),
                                          "text": texte[:480]}, {"Authorization": f"Bearer {os.environ['SMS_TOKEN']}"})
        return str(r.get("id") or r.get("message_id") or "")


FOURNISSEURS = {"whatsapp": WhatsAppCloud, "sms": PasserelleSMS}


def fournisseur(canal):
    """Le fournisseur du canal s'il est configuré, sinon l'autre canal configuré, sinon None (boîte d'envoi)."""
    f = FOURNISSEURS.get(canal)
    if f and f.disponible():
        return f
    return next((x for x in FOURNISSEURS.values() if x.disponible()), None)
