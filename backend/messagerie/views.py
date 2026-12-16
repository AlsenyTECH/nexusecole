from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.generics import ListAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from comptes.permissions import AbonnementValide, permission

from . import fournisseurs, services
from .models import AbonnementPush, Message, ReglagesMessages


class MessageSerializer(serializers.ModelSerializer):
    eleve_nom = serializers.SerializerMethodField()
    lien_whatsapp = serializers.SerializerMethodField()

    class Meta:
        model = Message
        fields = ["id", "type", "canal", "telephone", "destinataire", "texte", "eleve", "eleve_nom", "statut", "erreur",
                  "cree_le", "envoye_le", "lien_whatsapp", "urgent", "pousse_le", "lu_le"]

    def get_eleve_nom(self, m):
        return f"{m.eleve.prenom} {m.eleve.nom}" if m.eleve_id else ""

    def get_lien_whatsapp(self, m):
        from urllib.parse import quote
        ecole = self.context["request"].tenant
        n = fournisseurs.numero_international(m.telephone, ecole.infos_pays.indicatif, ecole.infos_pays.chiffres)
        return f"https://wa.me/{n}?text={quote(m.texte)}"


class MessagesView(ListAPIView):
    """Boîte d'envoi : tous les messages envoyés ou à envoyer (?type=&statut=&q=)."""

    serializer_class = MessageSerializer
    permission_classes = [AbonnementValide, permission("messages.envoyer")]

    def get_queryset(self):
        services.escalader()  # les notifications non lues depuis trop longtemps partent par téléphone
        qs = Message.objects.select_related("eleve")
        for p in ("type", "statut"):
            if v := self.request.query_params.get(p):
                qs = qs.filter(**{p: v})
        if q := self.request.query_params.get("q"):
            qs = qs.filter(destinataire__icontains=q) | qs.filter(eleve__nom__icontains=q) | qs.filter(telephone__icontains=q)
        return qs


class MessageActionView(APIView):
    """POST {action: renvoyer|marquer_envoye}."""

    permission_classes = [AbonnementValide, permission("messages.envoyer")]

    def post(self, request, pk):
        m = Message.objects.filter(pk=pk).first()
        if not m:
            raise ValidationError("Message introuvable.")
        action = request.data.get("action")
        if action == "renvoyer":
            services.expedier(m)
        elif action == "marquer_envoye":  # envoyé à la main depuis WhatsApp
            m.statut, m.envoye_le = Message.Statut.ENVOYE, timezone.now()
            m.save(update_fields=["statut", "envoye_le"])
        else:
            raise ValidationError("Action inconnue.")
        return Response(MessageSerializer(m, context={"request": request}).data)


class RelancesView(APIView):
    """POST {inscriptions: [ids]} : relance les familles dont des échéances échues restent impayées."""

    permission_classes = [AbonnementValide, permission("messages.envoyer")]

    def post(self, request):
        from scolarite.models import Inscription
        ids = request.data.get("inscriptions") or []
        envoyes, sans_contact = 0, 0
        for insc in Inscription.objects.filter(pk__in=ids).select_related("eleve", "classe"):
            m = services.relance(insc, par=request.user)
            if m:
                envoyes += 1
            else:
                sans_contact += 1
        return Response({"messages": envoyes, "ignores": sans_contact,
                         "mode": "automatique" if fournisseurs.fournisseur("whatsapp") else "boite_envoi"})


class ReglagesSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReglagesMessages
        fields = ["envoi_recu", "envoi_absence", "envoi_evaluation", "envoi_sortie", "envoi_infirmerie", "envoi_discipline",
                  "delai_escalade", "canal", "signature"]


class ReglagesMessagesView(APIView):
    permission_classes = [AbonnementValide, permission("messages.envoyer", "utilisateurs.gerer")]

    def get(self, request):
        d = ReglagesSerializer(ReglagesMessages.actuels()).data
        d["fournisseurs"] = {k: f.disponible() for k, f in fournisseurs.FOURNISSEURS.items()}
        return Response(d)

    def patch(self, request):
        s = ReglagesSerializer(ReglagesMessages.actuels(), data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        return self.get(request)


class PushView(APIView):
    """
    Notifications de l'application, pour tout compte connecté (parents surtout).
    GET : clé publique du serveur ; POST {endpoint, keys: {p256dh, auth}} : abonner cet appareil ; DELETE {endpoint}.
    """

    permission_classes = [IsAuthenticated, AbonnementValide]

    def get(self, request):
        from . import push
        return Response({"cle_publique": push.cle_publique(),
                         "appareils": AbonnementPush.objects.filter(utilisateur=request.user).count()})

    def post(self, request):
        point = str(request.data.get("endpoint") or "")
        cles = request.data.get("keys") or {}
        if not point.startswith("https://") or len(point) > 1000 or not cles.get("p256dh") or not cles.get("auth"):
            raise ValidationError("Abonnement de notification invalide.")
        AbonnementPush.objects.update_or_create(point=point, defaults={
            "utilisateur": request.user, "p256dh": str(cles["p256dh"])[:120], "auth": str(cles["auth"])[:40], "echecs": 0})
        return Response({"appareils": AbonnementPush.objects.filter(utilisateur=request.user).count()}, status=201)

    def delete(self, request):
        AbonnementPush.objects.filter(utilisateur=request.user, point=str(request.data.get("endpoint") or "")).delete()
        return Response(status=204)
