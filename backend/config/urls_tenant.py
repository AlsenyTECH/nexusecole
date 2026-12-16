"""URLs servies sur le sous-domaine d'une école."""
from django.http import JsonResponse
from clients.groupe import GroupeView
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from comptes.views import CompteViewSet, ConnexionView, MoiView, PersonnelViewSet, RafraichissementView, RoleViewSet
from pedagogie.views import (AbsenceViewSet, AppliquerCompositionsView, PlanificationCompositionsView, AppelView, BulletinViewSet, ConseilView, CoursViewSet,
                             EvaluationViewSet, JournalView, MatiereViewSet, ParametresView, PeriodeViewSet,
                             ReouvertureView, ResultatsView, SurveillanceViewSet, VerificationView)
from pedagogie.equipe import CreneauViewSet, EnseignantViewSet
from pedagogie.edt import (DiagnosticView, DisponibilitesView, GenerationViewSet, GrilleClasseView, GrilleView, MesDisponibilitesView,
                           PublierView, SalleViewSet)
from activites.views import ActiviteViewSet
from carte.views import (CarteEleveView, CartesView, ControleView, GrandLivreView, LectureCarteView, ParametresCarteView,
                         PassageViewSet, PhotoView, PointDeVenteViewSet, ArticleViewSet, PortefeuilleView,
                         RechargeGuichetView, ReglagesPaiementMobileView, SimulateurView, VenteViewSet, WebhookWaveView)
from scolarite.famille import (CodeSortieFamilleView, NotificationsFamilleView, BulletinFamilleView, EnfantRubriqueView, EnfantsView, PayerEcheanceMobileView, PayerEcheanceView, RechargeFamilleView,
                               RecuFamilleView, ReglagesPorteMonnaieView, TicketFamilleView)
from finances.views import (AnomaliesCaisseView, CaisseView, ClotureCaisseView, EcheancierView, GuichetView, RapprochementView, CaisseViewSet, FraisViewSet, ImpayesView, PaiementViewSet, RapportCaissesView,
                            SituationView, SouscriptionViewSet)
from scolarite.views import (AnneeScolaireViewSet, CertificatViewSet, ClasseViewSet, VerificationCertificatView, ConfigEcoleView, EleveViewSet, InscriptionViewSet,
                              DecisionsView, LienResponsableViewSet, ReinscriptionsView, ResponsableViewSet, TableauDeBordView)

router = DefaultRouter(trailing_slash=False)
router.register("annees", AnneeScolaireViewSet)
router.register("classes", ClasseViewSet)
router.register("eleves", EleveViewSet)
router.register("inscriptions", InscriptionViewSet)
router.register("personnel", PersonnelViewSet)
router.register("roles", RoleViewSet)
router.register("comptes", CompteViewSet, basename="compte")
router.register("enseignants", EnseignantViewSet, basename="enseignant")
router.register("responsables", ResponsableViewSet)
router.register("liens-responsables", LienResponsableViewSet)
router.register("certificats", CertificatViewSet)
router.register("creneaux", CreneauViewSet)
router.register("edt/salles", SalleViewSet)
router.register("edt/generations", GenerationViewSet)
router.register("souscriptions", SouscriptionViewSet)
router.register("caisses", CaisseViewSet)
router.register("points-de-vente", PointDeVenteViewSet)
router.register("articles", ArticleViewSet)
router.register("ventes", VenteViewSet)
router.register("passages", PassageViewSet)
router.register("activites", ActiviteViewSet, basename="activite")
router.register("frais", FraisViewSet)
router.register("paiements", PaiementViewSet)
router.register("periodes", PeriodeViewSet)
router.register("matieres", MatiereViewSet)
router.register("cours", CoursViewSet)
router.register("surveillances", SurveillanceViewSet)
router.register("evaluations", EvaluationViewSet)
router.register("absences", AbsenceViewSet)
router.register("bulletins", BulletinViewSet)

from comptes.securite_views import (DeuxFacteursView, JournalActionsView, RegistreTraitementsView, LienReinitialisationView,  # noqa: E402
                                    MotDePasseOublieView, ReinitialiserView)
from scolarite.export import ExportDonneesView
from scolarite.ministere import ExportMinistereView
from scolarite.accueil import AccueilView
from scolarite.pilotage import PilotageView
from scolarite.recherche import RechercheView
from scolarite.import_eleves import ImportElevesView, ModeleImportView  # noqa: E402
from scolarite.demarrage import DemarrageView, IdentiteEcoleView  # noqa: E402
from ia.views import (AppreciationsView, AssistantView, DecrochageView, EtatIAView, NotesPhotoView,  # noqa: E402
                      TresorerieView)
from messagerie.views import MessageActionView, MessagesView, PushView, RelancesView, ReglagesMessagesView  # noqa: E402
from finances.views import RecouvrementView  # noqa: E402
from gestion.views import (DepensesView, DepenseView, LectureFactureView, PetiteCaisseView, ReglagesGestionView,  # noqa: E402
                           TresorerieView as TresorerieEcoleView)
from transport.views import (ElevesTransportView, LigneView, LignesView, MesLignesView, PointageView,  # noqa: E402
                             SuiviView, TrajetView)
from etudes.views import (CahierView, NotesEpreuveView, SeanceView, SessionActionView, SessionsView,  # noqa: E402
                          SessionView)
from admissions.views import AdmissionPubliqueView, CandidaturesView, CandidatureView, SuiviAdmissionView  # noqa: E402
from gestion.views_rh import (AbsencesPersonnelView, BulletinPaieView, EmployesView, EmployeView, EtatPersonnelView,  # noqa: E402
                              JoursSansCoursView, PaieView, ReglagesPaieView)
from viescolaire.views import (DisciplineView, FicheSortieView, InfirmerieView, PersonnesAutoriseesView,  # noqa: E402
                               RechercheSortieView, RemisesView, SanteView, SignalementPublicView, SignalementsView,
                               SuiviSignalementView)

urlpatterns = [
    path("api/sante", lambda r: JsonResponse({"ok": True})),
    path("api/ecole/config", ConfigEcoleView.as_view()),
    path("api/auth/connexion", ConnexionView.as_view()),
    path("api/auth/mot-de-passe-oublie", MotDePasseOublieView.as_view()),
    path("api/auth/reinitialiser", ReinitialiserView.as_view()),
    path("api/moi/deux-facteurs", DeuxFacteursView.as_view()),
    path("api/comptes/<int:pk>/lien-reinitialisation", LienReinitialisationView.as_view()),
    path("api/journal-actions", JournalActionsView.as_view()),
    path("api/conformite/registre", RegistreTraitementsView.as_view()),
    path("api/ecole/export", ExportDonneesView.as_view()),
    path("api/exports/ministere", ExportMinistereView.as_view()),
    path("api/pilotage", PilotageView.as_view()),
    path("api/groupe", GroupeView.as_view()),
    path("api/recherche", RechercheView.as_view()),
    path("api/eleves/import", ImportElevesView.as_view()),
    path("api/ecole/demarrage", DemarrageView.as_view()),
    path("api/messages", MessagesView.as_view()),
    path("api/ia/etat", EtatIAView.as_view()),
    path("api/ia/appreciations", AppreciationsView.as_view()),
    path("api/ia/decrochage", DecrochageView.as_view()),
    path("api/ia/tresorerie", TresorerieView.as_view()),
    path("api/ia/notes-photo", NotesPhotoView.as_view()),
    path("api/ia/assistant", AssistantView.as_view()),
    path("api/messages/<int:pk>/action", MessageActionView.as_view()),
    path("api/messages/relances", RelancesView.as_view()),
    path("api/messages/reglages", ReglagesMessagesView.as_view()),
    path("api/ecole/identite", IdentiteEcoleView.as_view()),
    path("api/eleves/import/modele", ModeleImportView.as_view()),
    path("api/auth/rafraichir", RafraichissementView.as_view()),
    path("api/moi", MoiView.as_view()),
    path("api/tableau-de-bord", TableauDeBordView.as_view()),
    path("api/accueil", AccueilView.as_view()),
    path("api/inscriptions/<int:pk>/situation", SituationView.as_view()),
    path("api/finances/impayes", ImpayesView.as_view()),
    path("api/finances/recouvrement", RecouvrementView.as_view()),
    path("api/depenses", DepensesView.as_view()),
    path("api/depenses/lire-facture", LectureFactureView.as_view()),
    path("api/depenses/reglages", ReglagesGestionView.as_view()),
    path("api/depenses/<int:pk>", DepenseView.as_view()),
    path("api/petite-caisse", PetiteCaisseView.as_view()),
    path("api/tresorerie", TresorerieEcoleView.as_view()),
    path("api/admissions/public", AdmissionPubliqueView.as_view()),
    path("api/admissions/suivi", SuiviAdmissionView.as_view()),
    path("api/admissions", CandidaturesView.as_view()),
    path("api/admissions/<int:pk>", CandidatureView.as_view()),
    path("api/cahier-de-textes", CahierView.as_view()),
    path("api/cahier-de-textes/<int:pk>", SeanceView.as_view()),
    path("api/examens", SessionsView.as_view()),
    path("api/examens/<int:pk>", SessionView.as_view()),
    path("api/examens/<int:pk>/<str:action>", SessionActionView.as_view()),
    path("api/epreuves/<int:pk>/notes", NotesEpreuveView.as_view()),
    path("api/transport/lignes", LignesView.as_view()),
    path("api/transport/lignes/<int:pk>", LigneView.as_view()),
    path("api/transport/eleves", ElevesTransportView.as_view()),
    path("api/transport/eleves/<int:pk>", ElevesTransportView.as_view()),
    path("api/transport/suivi", SuiviView.as_view()),
    path("api/transport/mes-lignes", MesLignesView.as_view()),
    path("api/transport/trajets/<int:pk>", TrajetView.as_view()),
    path("api/transport/trajets/<int:pk>/<slug:action>", TrajetView.as_view()),
    path("api/transport/pointages/<int:pk>", PointageView.as_view()),
    path("api/rh/employes", EmployesView.as_view()),
    path("api/rh/employes/<int:pk>", EmployeView.as_view()),
    path("api/rh/absences", AbsencesPersonnelView.as_view()),
    path("api/rh/absences/<int:pk>", AbsencesPersonnelView.as_view()),
    path("api/rh/etat", EtatPersonnelView.as_view()),
    path("api/rh/jours-sans-cours", JoursSansCoursView.as_view()),
    path("api/rh/jours-sans-cours/<int:pk>", JoursSansCoursView.as_view()),
    path("api/paie", PaieView.as_view()),
    path("api/paie/reglages", ReglagesPaieView.as_view()),
    path("api/paie/bulletins/<int:pk>", BulletinPaieView.as_view()),
    path("api/paie/bulletins/<int:pk>/<str:action>", BulletinPaieView.as_view()),
    path("api/finances/caisse", CaisseView.as_view()),
    path("api/finances/guichet", GuichetView.as_view()),
    path("api/finances/clotures", ClotureCaisseView.as_view()),
    path("api/finances/anomalies", AnomaliesCaisseView.as_view()),
    path("api/pedagogie/parametres", ParametresView.as_view()),
    path("api/compositions/planifier", PlanificationCompositionsView.as_view()),
    path("api/compositions/appliquer", AppliquerCompositionsView.as_view()),
    path("api/pedagogie/journal", JournalView.as_view()),
    path("api/appel", AppelView.as_view()),
    path("api/edt/grille", GrilleView.as_view()),
    path("api/edt/grille/classes/<int:pk>", GrilleClasseView.as_view()),
    path("api/edt/diagnostic", DiagnosticView.as_view()),
    path("api/edt/disponibilites", DisponibilitesView.as_view()),
    path("api/edt/disponibilites/<int:pk>", DisponibilitesView.as_view()),
    path("api/edt/mes-disponibilites", MesDisponibilitesView.as_view()),
    path("api/edt/generations/<int:pk>/publier", PublierView.as_view()),
    path("api/resultats", ResultatsView.as_view()),
    path("api/conseils", ConseilView.as_view()),
    path("api/decisions", DecisionsView.as_view()),
    path("api/reinscriptions", ReinscriptionsView.as_view()),
    path("api/conseils/rouvrir", ReouvertureView.as_view()),
    path("api/verifier/<str:code>", VerificationView.as_view()),
    path("api/verifier-certificat/<str:code>", VerificationCertificatView.as_view()),
    path("api/push", PushView.as_view()),
    path("api/sorties/recherche", RechercheSortieView.as_view()),
    path("api/sorties/lire", FicheSortieView.as_view()),
    path("api/sorties/eleves/<int:pk>", FicheSortieView.as_view()),
    path("api/sorties/remises", RemisesView.as_view()),
    path("api/eleves/<int:pk>/personnes-autorisees", PersonnesAutoriseesView.as_view()),
    path("api/personnes-autorisees/<int:pk>", PersonnesAutoriseesView.as_view()),
    path("api/eleves/<int:pk>/sante", SanteView.as_view()),
    path("api/infirmerie", InfirmerieView.as_view()),
    path("api/discipline", DisciplineView.as_view()),
    path("api/discipline/<int:pk>", DisciplineView.as_view()),
    path("api/signalements", SignalementPublicView.as_view()),
    path("api/signalements/suivi", SuiviSignalementView.as_view()),
    path("api/signalements/gestion", SignalementsView.as_view()),
    path("api/signalements/gestion/<int:pk>", SignalementsView.as_view()),
    path("api/famille/notifications", NotificationsFamilleView.as_view()),
    path("api/famille/enfants/<int:pk>/codes-sortie", CodeSortieFamilleView.as_view()),
    path("api/famille/enfants/<int:pk>/codes-sortie/<int:code>", CodeSortieFamilleView.as_view()),
    path("api/famille/enfants", EnfantsView.as_view()),
    path("api/famille/enfants/<int:pk>/recharges", RechargeFamilleView.as_view()),
    path("api/famille/enfants/<int:pk>/reglages", ReglagesPorteMonnaieView.as_view()),
    path("api/famille/enfants/<int:pk>/tickets", TicketFamilleView.as_view()),
    path("api/famille/enfants/<int:pk>/echeances/<int:echeance>/payer", PayerEcheanceView.as_view()),
    path("api/famille/enfants/<int:pk>/echeances/<int:echeance>/payer-mobile", PayerEcheanceMobileView.as_view()),
    path("api/famille/enfants/<int:pk>/<slug:rubrique>", EnfantRubriqueView.as_view()),
    path("api/eleves/<int:pk>/photo", PhotoView.as_view()),
    path("api/eleves/<int:pk>/carte", CarteEleveView.as_view()),
    path("api/eleves/<int:pk>/porte-monnaie", PortefeuilleView.as_view()),
    path("api/eleves/<int:pk>/recharger", RechargeGuichetView.as_view()),
    path("api/cartes", CartesView.as_view()),
    path("api/cartes/lire", LectureCarteView.as_view()),
    path("api/cartes/parametres", ParametresCarteView.as_view()),
    path("api/controle", ControleView.as_view()),
    path("api/porte-monnaie/grand-livre", GrandLivreView.as_view()),
    path("api/finances/caisses", RapportCaissesView.as_view()),
    path("api/paiements-mobiles/simulateur/<str:reference>", SimulateurView.as_view()),
    path("api/paiements-mobiles/webhook/wave", WebhookWaveView.as_view()),
    path("api/paiements-mobiles/reglages", ReglagesPaiementMobileView.as_view()),
    path("api/rapprochement", RapprochementView.as_view()),
    path("api/inscriptions/<int:pk>/echeancier", EcheancierView.as_view()),
    path("api/famille/bulletins/<int:pk>", BulletinFamilleView.as_view()),
    path("api/famille/recus/<int:pk>", RecuFamilleView.as_view()),
    path("api/", include(router.urls)),
]
