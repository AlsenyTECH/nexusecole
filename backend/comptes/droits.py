"""
Catalogue des permissions d'une école et droits par défaut de chaque rôle.

Le directeur peut ensuite modifier les droits de chaque rôle et créer ses propres rôles (modèle RoleEcole).
Ajouter une permission = l'ajouter ici ; elle apparaît dans l'écran « Rôles et droits ».
"""
from .models import Role

# code : (rubrique du menu, libellé). Les rubriques suivent le menu de l'application, dans le même ordre :
# donner les droits d'une rubrique à un agent, c'est lui ouvrir cette rubrique.
CATALOGUE = {
    # Pilotage
    "pilotage.voir": ("Pilotage", "Voir le tableau de bord de direction : effectifs, assiduité, résultats, et l'assistant de direction"),
    # Élèves et inscriptions
    "eleves.voir": ("Élèves et inscriptions", "Voir les élèves"),
    "classes.toutes": ("Élèves et inscriptions", "Voir toutes les classes (sinon : uniquement les classes où l'on enseigne ou surveille)"),
    "eleves.gerer": ("Élèves et inscriptions", "Créer et modifier les élèves"),
    "responsables.gerer": ("Élèves et inscriptions", "Gérer les parents et tuteurs et leurs accès à l'application"),
    "inscriptions.gerer": ("Élèves et inscriptions", "Inscrire les élèves et modifier les inscriptions"),
    "admissions.traiter": ("Élèves et inscriptions", "Traiter les préinscriptions reçues en ligne et ouvrir ou fermer la page publique"),
    "cartes.gerer": ("Élèves et inscriptions", "Photos, impression, réémission et désactivation des cartes"),
    # Pédagogie
    "notes.voir": ("Pédagogie", "Voir les notes et les résultats"),
    "notes.saisir": ("Pédagogie", "Saisir les notes de ses cours / classes attribués"),
    "notes.saisir_toutes": ("Pédagogie", "Saisir les notes de toutes les classes"),
    "notes.valider": ("Pédagogie", "Valider les notes et tenir le conseil de classe"),
    "conseils.rouvrir": ("Pédagogie", "Rouvrir un conseil de classe tenu (annule les bulletins émis)"),
    "cahier.tenir": ("Pédagogie", "Remplir le cahier de textes de ses cours (leçons faites, devoirs à faire)"),
    "cahier.viser": ("Pédagogie", "Consulter et viser les cahiers de textes de toutes les classes"),
    "examens.gerer": ("Pédagogie", "Organiser les examens blancs : épreuves, salles, anonymat, publication des résultats"),
    "examens.noter": ("Pédagogie", "Saisir les notes des examens blancs"),
    "emploi_du_temps.gerer": ("Pédagogie", "Construire l'emploi du temps des classes"),
    # Vie scolaire
    "absences.saisir": ("Vie scolaire", "Faire l'appel et saisir les absences"),
    "acces.controler": ("Vie scolaire", "Contrôler les cartes à l'entrée (école et activités)"),
    "sorties.controler": ("Vie scolaire", "Remettre les élèves à la sortie (personnes autorisées, codes, journal des sorties)"),
    "discipline.voir": ("Vie scolaire", "Voir les incidents et les mérites des élèves"),
    "discipline.saisir": ("Vie scolaire", "Signaler un incident ou attribuer un mérite"),
    "sante.voir": ("Vie scolaire", "Consulter le dossier médical complet des élèves et le cahier d'infirmerie"),
    "sante.gerer": ("Vie scolaire", "Tenir le dossier médical et le cahier d'infirmerie"),
    "signalements.traiter": ("Vie scolaire", "Lire et traiter les signalements anonymes (harcèlement, violences)"),
    # Frais de scolarité
    "frais.voir": ("Frais de scolarité", "Voir les échéances et les paiements"),
    "frais.encaisser": ("Frais de scolarité", "Encaisser un paiement et émettre un reçu"),
    "frais.rapports": ("Frais de scolarité", "Voir les impayés et la caisse"),
    "frais.annuler": ("Frais de scolarité", "Valider l'annulation d'un paiement (jamais un paiement qu'on a soi-même encaissé)"),
    "caisse.superviser": ("Frais de scolarité", "Contrôler les caisses : écarts de clôture, annulations, anomalies"),
    "frais.parametrer": ("Frais de scolarité", "Gérer la grille des frais"),
    "services.gerer": ("Frais de scolarité", "Inscrire les élèves aux services (transport, cantine, études…)"),
    # Services annexes
    "portefeuille.voir": ("Services annexes", "Cantine et boutique : voir les porte-monnaie et leurs mouvements"),
    "portefeuille.recharger": ("Services annexes", "Recharger un porte-monnaie au guichet"),
    "ventes.encaisser": ("Services annexes", "Vendre aux points de vente (cantine, boutique…) par la carte"),
    "ventes.parametrer": ("Services annexes", "Gérer les caisses, points de vente, articles et règles d'accès"),
    "activites.gerer": ("Services annexes", "Créer les activités payantes et vendre les tickets"),
    "transport.gerer": ("Services annexes", "Gérer les lignes, les arrêts, les élèves transportés et suivre les cars"),
    "transport.conduire": ("Services annexes", "Conduire ou accompagner un car : démarrer le trajet, pointer les montées et les descentes"),
    # Comptabilité et RH
    "depenses.saisir": ("Comptabilité et RH", "Enregistrer une dépense (au-delà du seuil, elle attend une validation)"),
    "depenses.valider": ("Comptabilité et RH", "Valider ou refuser les dépenses, approvisionner la petite caisse, fixer les seuils"),
    "tresorerie.voir": ("Comptabilité et RH", "Voir la trésorerie : ce qui entre, ce qui sort, par mois et par catégorie"),
    "personnel.pointer": ("Comptabilité et RH", "Noter les absences et remplacements du personnel, voir l'état mensuel des heures"),
    "paie.gerer": ("Comptabilité et RH", "Voir les salaires, préparer, valider et payer les bulletins de paie"),
    # Administration
    "scolarite.parametrer": ("Administration", "Gérer les années scolaires, les classes et les cours"),
    "utilisateurs.gerer": ("Administration", "Créer les comptes du personnel et des enseignants"),
    "roles.gerer": ("Administration", "Créer et modifier les rôles et leurs droits"),
    "messages.envoyer": ("Administration", "Voir la boîte d'envoi WhatsApp/SMS et relancer les familles"),
    "journal.voir": ("Administration", "Consulter le journal des actions sensibles (connexions, annulations, droits…)"),
    "donnees.exporter": ("Administration", "Exporter toutes les données de l'école (sauvegarde, PLANETE)"),
}
PERMISSIONS = {code: libelle for code, (_, libelle) in CATALOGUE.items()}

# Rôles d'origine de chaque école : (nom, description, droits par défaut)
ROLES_ORIGINE = {
    Role.DIRECTEUR: ("Directeur", "Tous les droits, y compris ceux ajoutés plus tard.", []),
    Role.SECRETAIRE: ("Secrétariat", "Dossiers des élèves, familles et inscriptions.", [
        "eleves.voir", "classes.toutes", "eleves.gerer", "responsables.gerer", "inscriptions.gerer", "admissions.traiter", "frais.voir", "notes.voir",
        "services.gerer", "cartes.gerer", "portefeuille.voir", "messages.envoyer", "sorties.controler", "discipline.voir"]),
    Role.COMPTABLE: ("Comptable / Caissier", "Encaissements, reçus et impayés.", [
        "eleves.voir", "classes.toutes", "frais.voir", "frais.encaisser", "frais.rapports",
        "services.gerer", "portefeuille.voir", "portefeuille.recharger", "ventes.encaisser", "messages.envoyer",
        "depenses.saisir"]),
    Role.ENSEIGNANT: ("Enseignant", "Ses classes : notes, appel, emploi du temps.", [
        "eleves.voir", "notes.voir", "notes.saisir", "absences.saisir", "discipline.voir", "discipline.saisir",
        "cahier.tenir", "examens.noter"]),
    Role.SURVEILLANT: ("Surveillant", "Les classes qui lui sont affectées : appel, notes, contrôle des cartes.", [
        "eleves.voir", "notes.voir", "notes.saisir", "absences.saisir", "acces.controler",
        "sorties.controler", "discipline.voir", "discipline.saisir"]),
}

# Le directeur a toujours toutes les permissions : il ne peut pas se bloquer lui-même.
ROLES_TOUS_DROITS = {Role.DIRECTEUR}
# Parents et élèves : un espace à part, jamais de droits de gestion.
ROLES_SANS_DROITS = {Role.PARENT, Role.ELEVE}
