"""Données de démonstration réalistes pour l'école de démo (développement uniquement)."""
from datetime import date, timedelta

from django.utils import timezone
from django_tenants.utils import schema_context

from comptes.models import Role, Utilisateur
from finances.models import Frais
from finances.services import encaisser, generer_echeances
from scolarite.models import AnneeScolaire, Classe, Eleve, Inscription

ELEVES = [
    ("Aminata", "Ndiaye", "F", "6e A"), ("Cheikh", "Mbaye", "M", "6e A"), ("Fatou", "Sow", "F", "6e A"),
    ("Moussa", "Diop", "M", "6e A"), ("Awa", "Fall", "F", "5e A"), ("Ibrahima", "Sarr", "M", "5e A"),
    ("Khady", "Ba", "F", "5e A"), ("Ousmane", "Diallo", "M", "4e A"), ("Mariama", "Cissé", "F", "4e A"),
    ("Pape", "Gueye", "M", "4e A"), ("Ndeye", "Faye", "F", "3e A"), ("Mamadou", "Kane", "M", "3e A"),
    ("Coumba", "Thiam", "F", "3e A"), ("Abdou", "Seck", "M", "CM2 A"), ("Seynabou", "Diouf", "F", "CM2 A"),
    ("Babacar", "Ndour", "M", "CM2 A"),
]
# Ce que chaque famille a déjà payé (en FCFA), dans l'ordre de la liste ci-dessus
PAYE = [50_000, 30_000, 50_000, 0, 30_000, 50_000, 70_000, 30_000, 0, 50_000, 30_000, 50_000, 15_000, 45_000, 30_000, 0]


def remplir(ecole):
    with schema_context(ecole.schema_name):
        if AnneeScolaire.objects.exists():
            return False
        an = timezone.localdate().year if timezone.localdate().month >= 8 else timezone.localdate().year - 1
        annee = AnneeScolaire.objects.create(libelle=f"{an}-{an + 1}", debut=date(an, 10, 1), fin=date(an + 1, 7, 31), active=True)
        classes = {}
        for nom, niveau in (("CM2 A", "CM2"), ("6e A", "6e"), ("5e A", "5e"), ("4e A", "4e"), ("3e A", "3e")):
            classes[nom] = Classe.objects.create(annee=annee, nom=nom, niveau=niveau)

        debut = date(an, 10, 5)
        Frais.objects.create(annee=annee, libelle="Frais d'inscription", categorie="inscription", montant=30_000, premiere_echeance=debut)
        Frais.objects.create(annee=annee, libelle="Mensualité collège", categorie="scolarite", montant=20_000,
                             periodicite="mensuel", nombre_echeances=10, premiere_echeance=debut, niveaux=["6e", "5e", "4e", "3e"])
        Frais.objects.create(annee=annee, libelle="Mensualité élémentaire", categorie="scolarite", montant=15_000,
                             periodicite="mensuel", nombre_echeances=10, premiere_echeance=debut, niveaux=["CM2"])
        Frais.objects.create(annee=annee, libelle="Tenue scolaire", categorie="tenue", montant=12_000, premiere_echeance=date(an, 11, 15))

        caissier = Utilisateur.objects.filter(email="caisse@lycee-demo.sn").first() or Utilisateur.objects.create_user(
            "caisse@lycee-demo.sn", "Demo-Nexus-2026", prenom="Moustapha", nom="Sy", role=Role.COMPTABLE)
        if not Utilisateur.objects.filter(email="prof@lycee-demo.sn").exists():
            Utilisateur.objects.create_user("prof@lycee-demo.sn", "Demo-Nexus-2026", prenom="Rokhaya", nom="Ndiaye",
                                            role=Role.ENSEIGNANT)

        for i, ((prenom, nom, sexe, classe), paye) in enumerate(zip(ELEVES, PAYE), start=1):
            eleve = Eleve.objects.create(matricule=f"{an}-{i:03d}", prenom=prenom, nom=nom, sexe=sexe,
                                         telephone_parent=f"77 {100 + i * 7} {10 + i:02d} {20 + i:02d}", classe=classes[classe])
            insc = Inscription.objects.create(eleve=eleve, classe=classes[classe],
                                              reduction_pct=50 if i == 7 else 0, motif_reduction="Fratrie" if i == 7 else "")
            generer_echeances(insc)
            if paye:
                moyen = ["especes", "wave", "orange_money"][i % 3]
                encaisser(insc, montant=paye, moyen=moyen, reference="" if moyen == "especes" else f"TX{i:05d}", encaisse_par=caissier)
        return True


MATIERES_COLLEGE = [("Mathématiques", 4), ("Français", 4), ("Anglais", 2), ("Sciences de la vie et de la Terre", 2),
                    ("Histoire-Géographie", 2), ("Éducation physique", 1)]
MATIERES_CM2 = [("Calcul", 3), ("Français", 3), ("Éveil scientifique", 2)]
ENSEIGNANTS = [("prof@lycee-demo.sn", "Rokhaya", "Ndiaye"), ("prof.francais@lycee-demo.sn", "Alioune", "Badiane"),
               ("prof.anglais@lycee-demo.sn", "Fatou", "Camara")]


def remplir_pedagogie(ecole):
    """Matières, cours, enseignants, surveillant, périodes, notes et absences de démo (idempotent)."""
    import random

    from pedagogie import services
    from pedagogie.models import Cours, Evaluation, Matiere, Periode, Surveillance

    with schema_context(ecole.schema_name):
        annee = AnneeScolaire.objects.filter(active=True).first()
        if not annee or Matiere.objects.exists():
            return False
        profs = []
        for email, prenom, nom in ENSEIGNANTS:
            u = Utilisateur.objects.filter(email=email).first() or Utilisateur.objects.create_user(
                email, "Demo-Nexus-2026", prenom=prenom, nom=nom, role=Role.ENSEIGNANT)
            profs.append(u)
        surv = Utilisateur.objects.filter(email="surveillant@lycee-demo.sn").first() or Utilisateur.objects.create_user(
            "surveillant@lycee-demo.sn", "Demo-Nexus-2026", prenom="Lamine", nom="Sène", role=Role.SURVEILLANT)

        for classe in Classe.objects.filter(annee=annee):
            primaire = classe.niveau in ("CI", "CP", "CE1", "CE2", "CM1", "CM2")
            if primaire and classe.bareme != 10:
                classe.bareme = 10
                classe.save(update_fields=["bareme"])
            for k, (nom, coef) in enumerate(MATIERES_CM2 if primaire else MATIERES_COLLEGE):
                Cours.objects.create(classe=classe, matiere=Matiere.objects.get_or_create(nom=nom)[0], coefficient=coef,
                                     enseignant=profs[0] if k == 0 else profs[1] if "Français" in nom else profs[2] if k == 2 else None)
            if classe.niveau in ("6e", "5e"):
                Surveillance.objects.create(classe=classe, surveillant=surv)

        # Découpage officiel du pays de l'école (2 semestres au Sénégal)
        if not annee.periodes.exists():
            services.generer_periodes(annee)
        t1 = Periode.objects.get(annee=annee, ordre=1)

        # Notes de la 1re période pour la 6e A (tirage reproductible)
        hasard = random.Random(2026)
        directeur = Utilisateur.objects.filter(role=Role.DIRECTEUR).first()
        jour = min(timezone.localdate(), t1.fin)
        for cours in Cours.objects.filter(classe__nom="6e A").select_related("classe"):
            for titre, type_ in (("Devoir n°1", "devoir"), ("Devoir n°2", "devoir")):
                ev = Evaluation.objects.create(cours=cours, periode=t1, type=type_, titre=titre, date=jour, sur=20,
                                               creee_par=cours.enseignant or directeur)
                saisies = [{"inscription": i.pk, "valeur": round(min(20, max(3, hasard.gauss(12, 3.5))) * 4) / 4}
                           for i in Inscription.objects.filter(classe=cours.classe)]
                services.enregistrer_notes(ev, saisies, directeur)

        from pedagogie.models import Absence
        for k, insc in enumerate(Inscription.objects.filter(classe__nom__in=["6e A", "5e A"])[:4]):
            Absence.objects.create(inscription=insc, date=jour, creneau="matin", type="absence" if k % 2 == 0 else "retard",
                                   saisie_par=surv)
        return True


def remplir_familles(ecole):
    """Parents, tuteur avec accès à l'application, fiches des enseignants, emploi du temps (idempotent)."""
    from datetime import time

    from pedagogie.models import Cours, Creneau, Evaluation, Matiere, Periode, ProfilEnseignant
    from scolarite.models import LienResponsable, Responsable
    from scolarite.services import creer_acces

    with schema_context(ecole.schema_name):
        annee = AnneeScolaire.objects.filter(active=True).first()
        if not annee or Responsable.objects.exists() or not Matiere.objects.exists():
            return False

        # Un parent par élève (le père, avec le numéro déjà connu), la mère pour quelques-uns
        for i, eleve in enumerate(Eleve.objects.order_by("matricule")):
            pere = Responsable.objects.create(prenom=["Mamadou", "Ibrahima", "Cheikh", "Abdoulaye"][i % 4], nom=eleve.nom,
                                              telephone=eleve.telephone_parent or f"77 000 00 {i:02d}", profession="Commerçant")
            LienResponsable.objects.create(eleve=eleve, responsable=pere, lien="pere", contact_principal=True)
            if i % 3 == 0:
                mere = Responsable.objects.create(prenom=["Mame Diarra", "Astou", "Bineta"][i % 3], nom=eleve.nom,
                                                  telephone=f"76 {200 + i} 45 {10 + i:02d}", profession="Enseignante")
                LienResponsable.objects.create(eleve=eleve, responsable=mere, lien="mere")

        # Compte de démo « parent » : la mère d'Aminata Ndiaye (6e A), aussi tutrice légale de Babacar Ndour (CM2 A)
        aminata = Eleve.objects.filter(prenom="Aminata", nom="Ndiaye").first()
        babacar = Eleve.objects.filter(prenom="Babacar", nom="Ndour").first()
        if aminata:
            maman = LienResponsable.objects.filter(eleve=aminata, lien="mere").first()
            maman = maman.responsable if maman else Responsable.objects.create(prenom="Mame Diarra", nom="Ndiaye", telephone="76 200 45 10")
            if not LienResponsable.objects.filter(eleve=aminata, responsable=maman).exists():
                LienResponsable.objects.create(eleve=aminata, responsable=maman, lien="mere")
            if babacar:
                LienResponsable.objects.create(eleve=babacar, responsable=maman, lien="tuteur")
            creer_acces(maman, "parent@lycee-demo.sn", "Demo-Nexus-2026")

        # Fiches des enseignants
        maths, francais = Matiere.objects.filter(nom="Mathématiques").first(), Matiere.objects.filter(nom="Français").first()
        anglais = Matiere.objects.filter(nom="Anglais").first()
        for email, statut, matiere, diplome in (("prof@lycee-demo.sn", "permanent", maths, "CAES de mathématiques"),
                                                ("prof.francais@lycee-demo.sn", "permanent", francais, "CAES de lettres"),
                                                ("prof.anglais@lycee-demo.sn", "vacataire", anglais, "Licence d'anglais")):
            u = Utilisateur.objects.filter(email=email).first()
            if u:
                profil, _ = ProfilEnseignant.objects.get_or_create(utilisateur=u, defaults={"statut": statut, "diplome": diplome})
                if matiere:
                    profil.matieres.add(matiere)

        # Emploi du temps : chaque cours, deux heures par semaine, sans chevauchement de classe ni d'enseignant
        plages = [(time(8), time(10)), (time(10, 15), time(12, 15)), (time(15), time(17))]
        occupe = set()
        for classe in Classe.objects.filter(annee=annee).order_by("niveau", "nom"):
            for k, cours in enumerate(Cours.objects.filter(classe=classe).order_by("-coefficient", "matiere__nom")):
                for n in range(15):
                    jour, (debut, fin) = (n + k * 2) % 5 + 1, plages[(n + k) % 3]
                    cles = {("classe", classe.pk, jour, debut)} | ({("prof", cours.enseignant_id, jour, debut)} if cours.enseignant_id else set())
                    if not cles & occupe:
                        occupe |= cles
                        Creneau.objects.create(cours=cours, jour=jour, debut=debut, fin=fin, salle=f"S{classe.pk}")
                        break

        # Une composition à venir en 6e A (visible dans l'espace famille)
        cours = Cours.objects.filter(classe__nom="6e A", matiere=maths).first()
        t1 = Periode.objects.filter(annee=annee, ordre=1).first()
        if cours and t1:
            Evaluation.objects.create(cours=cours, periode=t1, type="composition", titre=f"Composition du {t1.nom}",
                                      date=timezone.localdate() + timedelta(days=10), sur=20, creee_par=cours.enseignant)
        return True


# Heures par semaine, découpage en séances, matière lourde, salle spécialisée
VOLUMES = {"Mathématiques": (5, "2+2+1", True, None), "Français": (5, "2+2+1", True, None), "Anglais": (3, "", False, None),
           "Sciences de la vie et de la Terre": (2, "2", True, "Laboratoire"), "Histoire-Géographie": (3, "2+1", False, None),
           "Éducation physique": (2, "2", False, "Terrain de sport"), "Calcul": (5, "2+2+1", True, None),
           "Éveil scientifique": (2, "1+1", False, None)}


def remplir_edt(ecole):
    """Données du générateur d'emplois du temps : volumes, salles spécialisées, disponibilités (idempotent)."""
    from pedagogie.models import Cours, Disponibilite, GrilleHoraire, Matiere, SalleSpecialisee

    with schema_context(ecole.schema_name):
        if SalleSpecialisee.objects.exists() or not Matiere.objects.exists():
            return False
        GrilleHoraire.actuelle()
        salles = {nom: SalleSpecialisee.objects.create(nom=nom, nombre=1) for nom in ("Laboratoire", "Terrain de sport")}
        for matiere in Matiere.objects.all():
            volume, decoupage, lourde, salle = VOLUMES.get(matiere.nom, (2, "", False, None))
            matiere.lourde, matiere.salle = lourde, salles.get(salle)
            matiere.save(update_fields=["lourde", "salle"])
            Cours.objects.filter(matiere=matiere, volume_horaire__isnull=True).update(volume_horaire=volume, decoupage=decoupage)
        # La professeure d'anglais est vacataire : elle enseigne ailleurs le lundi et le mardi
        vacataire = Utilisateur.objects.filter(email="prof.anglais@lycee-demo.sn").first()
        if vacataire:
            Disponibilite.objects.create(enseignant=vacataire, indispo=[[j, i] for j in (1, 2) for i in range(7)],
                                         valide_le=timezone.now())
        # Le professeur de maths propose de garder le mercredi matin libre (à valider par la direction)
        maths = Utilisateur.objects.filter(email="prof@lycee-demo.sn").first()
        if maths:
            Disponibilite.objects.create(enseignant=maths, indispo_propose=[[3, i] for i in range(5)], prefere_propose=[],
                                         propose_le=timezone.now())
        return True


# Lycée : (niveau, {matière: (heures, séances, coefficient, dominante de la série)})
MATH, PC, SVT, FR, ANG, ESP, HG, EPS, PHILO = ("Mathématiques", "Physique-Chimie", "Sciences de la vie et de la Terre", "Français",
                                             "Anglais", "Espagnol", "Histoire-Géographie", "Éducation physique", "Philosophie")
LYCEE = {
    "Seconde S": ("Seconde", {MATH: (5, "2+2+1", 5, True), PC: (4, "2+2", 4, True), SVT: (3, "2+1", 3, True), FR: (5, "2+2+1", 3, False),
                              ANG: (3, "", 2, False), ESP: (3, "2+1", 2, False), HG: (3, "2+1", 2, False), EPS: (2, "2", 1, False)}),
    "Seconde L": ("Seconde", {FR: (6, "2+2+2", 5, True), ANG: (4, "2+2", 4, True), ESP: (4, "2+2", 3, False), HG: (4, "2+2", 3, True),
                              MATH: (3, "2+1", 2, False), SVT: (2, "2", 2, False), EPS: (2, "2", 1, False)}),
    "Première S1": ("Première", {MATH: (7, "2+2+2+1", 8, True), PC: (7, "2+2+2+1", 8, True), SVT: (2, "2", 2, False),
                                 FR: (4, "2+2", 3, False), ANG: (3, "", 2, False), HG: (2, "2", 2, False), EPS: (2, "2", 1, False)}),
    "Première S2": ("Première", {MATH: (5, "2+2+1", 5, True), PC: (5, "2+2+1", 5, True), SVT: (5, "2+2+1", 5, True),
                                 FR: (4, "2+2", 3, False), ANG: (3, "", 2, False), HG: (2, "2", 2, False), EPS: (2, "2", 1, False)}),
    "Première L": ("Première", {FR: (5, "2+2+1", 5, True), PHILO: (3, "2+1", 4, True), ANG: (4, "2+2", 4, False), ESP: (4, "2+2", 3, False),
                                HG: (4, "2+2", 4, True), MATH: (2, "2", 2, False), SVT: (2, "2", 2, False), EPS: (2, "2", 1, False)}),
    "Terminale S2": ("Terminale", {MATH: (5, "2+2+1", 5, True), PC: (5, "2+2+1", 6, True), SVT: (5, "2+2+1", 6, True),
                                   PHILO: (3, "2+1", 2, False), FR: (3, "2+1", 3, False), ANG: (2, "", 2, False), HG: (2, "2", 2, False),
                                   EPS: (2, "2", 1, False)}),
    "Terminale L2": ("Terminale", {PHILO: (7, "2+2+2+1", 6, True), FR: (5, "2+2+1", 4, True), ANG: (4, "2+2", 3, False),
                                   ESP: (4, "2+2", 3, False), HG: (4, "2+2", 4, True), MATH: (2, "2", 2, False), SVT: (2, "2", 2, False),
                                   EPS: (2, "2", 1, False)}),
}
# Professeurs du lycée : (email, prénom, nom, statut, matière, classes ; "college" = aussi les classes du collège sans enseignant)
PROFS_LYCEE = [
    ("moussa.diallo", "Moussa", "Diallo", "permanent", MATH, ["Seconde S", "Seconde L", "Première S1", "Terminale L2"]),
    ("ibrahima.sarr", "Ibrahima", "Sarr", "permanent", MATH, ["Première S2", "Première L", "Terminale S2"]),
    ("cheikh.ndao", "Cheikh", "Ndao", "permanent", PC, ["Seconde S", "Première S1"]),
    ("mariama.ba", "Mariama", "Ba", "permanent", PC, ["Première S2", "Terminale S2"]),
    ("aminata.sow", "Aminata", "Sow", "permanent", SVT, list(LYCEE)),
    ("adama.kane", "Adama", "Kane", "stagiaire", SVT, ["college"]),
    ("ousmane.faye", "Ousmane", "Faye", "permanent", FR, ["Seconde S", "Seconde L", "Première S1"]),
    ("khady.diouf", "Khady", "Diouf", "permanent", FR, ["Première S2", "Première L", "Terminale S2", "Terminale L2"]),
    ("seydou.cisse", "Seydou", "Cissé", "permanent", PHILO, ["Première L", "Terminale S2", "Terminale L2"]),
    ("abdoulaye.gueye", "Abdoulaye", "Guèye", "permanent", ANG, list(LYCEE)),
    ("ndeye.fall", "Ndèye Fatou", "Fall", "vacataire", ESP, ["Seconde S", "Seconde L", "Première L", "Terminale L2"]),
    ("pape.mbaye", "Pape", "Mbaye", "permanent", HG, list(LYCEE)),
    ("awa.ndour", "Awa", "Ndour", "vacataire", HG, ["college"]),
    ("mamadou.thiam", "Mamadou", "Thiam", "permanent", EPS, list(LYCEE) + ["college"]),
]


def remplir_lycee(ecole):
    """
    Classes du lycée (séries S et L), leurs cours et leurs professeurs. Idempotent élément par élément :
    une classe, un cours ou un professeur déjà présents (créés à la main par exemple) sont gardés, on complète le reste.
    """
    from pedagogie.models import Cours, Matiere, ProfilEnseignant, SalleSpecialisee

    with schema_context(ecole.schema_name):
        annee = AnneeScolaire.objects.filter(active=True).first()
        if not annee or not Matiere.objects.exists():
            return False
        ajouts = 0
        matieres = {nom: Matiere.objects.get_or_create(nom=nom)[0] for nom in (MATH, PC, SVT, FR, ANG, ESP, HG, EPS, PHILO)}
        labo = SalleSpecialisee.objects.filter(nom="Laboratoire").first()
        if labo and labo.nombre < 2:  # le lycée partage le laboratoire : l'école en a deux
            labo.nombre = 2
            labo.save(update_fields=["nombre"])
        cours = {}
        for nom, (niveau, programme) in LYCEE.items():
            classe, cree = Classe.objects.get_or_create(annee=annee, nom=nom, defaults={"niveau": niveau})
            ajouts += cree
            for matiere, (heures, seances, coef, dominante) in programme.items():
                c, cree = Cours.objects.get_or_create(classe=classe, matiere=matieres[matiere], defaults={
                    "coefficient": coef, "volume_horaire": heures, "decoupage": seances, "lourde": dominante})
                if not cree and not c.volume_horaire:
                    c.volume_horaire, c.decoupage, c.lourde = heures, seances, dominante
                    c.save(update_fields=["volume_horaire", "decoupage", "lourde"])
                ajouts += cree
                cours[nom, matiere] = c
        college = Classe.objects.filter(annee=annee, niveau__in=["6e", "5e", "4e", "3e"])
        for identifiant, prenom, nom, statut, matiere, classes in PROFS_LYCEE:
            email = f"{identifiant}@lycee-demo.sn"
            u = Utilisateur.objects.filter(email=email).first()
            if u is None:
                u = Utilisateur.objects.create_user(email, "Demo-Nexus-2026", prenom=prenom, nom=nom, role=Role.ENSEIGNANT)
                ajouts += 1
            profil, _ = ProfilEnseignant.objects.get_or_create(utilisateur=u, defaults={"statut": statut})
            profil.matieres.add(matieres[matiere])
            for c in classes:
                if c == "college":
                    Cours.objects.filter(classe__in=college, matiere=matieres[matiere], enseignant__isnull=True).update(enseignant=u)
                elif (c, matiere) in cours and cours[c, matiere].enseignant_id is None:
                    cours[c, matiere].enseignant = u
                    cours[c, matiere].save(update_fields=["enseignant"])
        return ajouts > 0


# Disponibilités de démonstration, en heures (pour rester justes si l'école change sa grille).
# (email, jours indisponibles, heures indisponibles {jour: "matin" | "apres_midi" | [heures]}, préférences, proposition à valider ?)
MATIN, APRES_MIDI = "matin", "apres_midi"
DISPONIBILITES = [
    ("moussa.diallo", {3: "tout"}, {j: MATIN for j in (1, 2, 4, 5)}, False),          # enseigne à l'université le mercredi
    ("ibrahima.sarr", {1: MATIN}, {}, False),
    ("cheikh.ndao", {5: APRES_MIDI}, {2: MATIN, 4: MATIN}, False),
    ("mariama.ba", {6: "tout"}, {}, False),
    ("aminata.sow", {}, {j: MATIN for j in range(1, 7)}, False),                      # préfère les matins (labo)
    ("adama.kane", {1: "tout", 2: "tout"}, {}, False),                                # stagiaire : formation lundi et mardi
    ("ousmane.faye", {4: APRES_MIDI}, {}, False),
    ("khady.diouf", {3: MATIN}, {}, True),                                            # proposition à valider
    ("seydou.cisse", {6: "tout", 1: ["08:00"]}, {}, False),
    ("abdoulaye.gueye", {5: MATIN}, {1: APRES_MIDI, 2: APRES_MIDI}, True),            # proposition à valider
    ("ndeye.fall", {4: "tout"}, {}, False),                                           # vacataire : autre lycée le jeudi
    ("pape.mbaye", {2: APRES_MIDI}, {}, False),
    ("awa.ndour", {1: "tout", 2: "tout"}, {3: MATIN}, False),                         # vacataire
    ("mamadou.thiam", {}, {j: ["08:00", "09:00"] for j in range(1, 7)}, False),       # EPS à la fraîche
    ("prof.francais", {6: "tout"}, {}, False),
]


def remplir_disponibilites(ecole):
    """Disponibilités variées pour tester le générateur ; un professeur qui en a déjà garde les siennes (idempotent)."""
    from pedagogie.models import Disponibilite, GrilleHoraire

    with schema_context(ecole.schema_name):
        heures = GrilleHoraire.actuelle().heures

        def cases(regles):
            sortie = []
            for jour, quoi in regles.items():
                for i, h in enumerate(heures):
                    if quoi == "tout" or (quoi == MATIN and h < "13:00") or (quoi == APRES_MIDI and h >= "13:00") \
                            or (isinstance(quoi, list) and h in quoi):
                        sortie.append([jour, i])
            return sorted(sortie)

        ajouts = 0
        for identifiant, indispo, prefere, a_valider in DISPONIBILITES:
            u = Utilisateur.objects.filter(email=f"{identifiant}@lycee-demo.sn").first()
            if u is None or Disponibilite.objects.filter(enseignant=u).exists():
                continue
            ind, pre = cases(indispo), [c for c in cases(prefere) if c not in cases(indispo)]
            if a_valider:
                Disponibilite.objects.create(enseignant=u, indispo_propose=ind, prefere_propose=pre, propose_le=timezone.now())
            else:
                Disponibilite.objects.create(enseignant=u, indispo=ind, prefere=pre, valide_le=timezone.now())
            ajouts += 1
        return ajouts > 0


def remplir_carte(ecole):
    """Services à la carte, points de vente, recharges, ventes et activités de démonstration (idempotent)."""
    from activites import services as billetterie
    from activites.models import Activite
    from carte import services as cartes
    from carte.models import Article, Mouvement, PointDeVente, Vente
    from finances.models import Caisse
    from finances.services import souscrire

    with schema_context(ecole.schema_name):
        annee = AnneeScolaire.objects.filter(active=True).first()
        if not annee or PointDeVente.objects.exists():
            return False
        debut = date(annee.debut.year, 10, 5)
        transport = Frais.objects.create(annee=annee, libelle="Transport – zone 1", categorie="transport", montant=10_000,
                                         periodicite="mensuel", nombre_echeances=10, premiere_echeance=debut, obligatoire=False)
        Frais.objects.create(annee=annee, libelle="Transport – zone 2", categorie="transport", montant=15_000,
                             periodicite="mensuel", nombre_echeances=10, premiere_echeance=debut, obligatoire=False)
        cantine = Frais.objects.create(annee=annee, libelle="Cantine (forfait mensuel)", categorie="cantine", montant=12_500,
                                       periodicite="mensuel", nombre_echeances=10, premiere_echeance=debut, obligatoire=False)
        Frais.objects.create(annee=annee, libelle="Études surveillées", categorie="etudes", montant=7_500,
                             periodicite="mensuel", nombre_echeances=9, premiere_echeance=debut, obligatoire=False,
                             niveaux=["3e"])
        directeur = Utilisateur.objects.filter(role=Role.DIRECTEUR).first()
        caissier = Utilisateur.objects.filter(email="caisse@lycee-demo.sn").first() or directeur
        inscriptions = list(Inscription.objects.filter(annee=annee).select_related("eleve", "classe").order_by("eleve__matricule"))
        for i, insc in enumerate(inscriptions):
            if i % 3 == 0:
                souscrire(insc, transport, par=directeur)
            if i % 2 == 0:
                souscrire(insc, cantine, par=directeur)

        ecole_caisse = Caisse.de_l_ecole()
        pdv = PointDeVente.objects.create(nom="Cantine", caisse=ecole_caisse)
        repas = Article.objects.create(point_de_vente=pdv, nom="Repas du midi", prix=500)
        Article.objects.create(point_de_vente=pdv, nom="Petit-déjeuner", prix=300)
        jus = Article.objects.create(point_de_vente=pdv, nom="Jus de bissap", prix=200)
        boutique = PointDeVente.objects.create(nom="Boutique (uniformes)", caisse=ecole_caisse)
        for nom, prix in (("Chemise de l'école", 4_000), ("Pantalon / jupe", 5_000), ("Tenue de sport", 6_000), ("Cravate", 1_500)):
            Article.objects.create(point_de_vente=boutique, nom=nom, prix=prix)

        # Recharges et quelques achats à la cantine
        for i, insc in enumerate(inscriptions[:10]):
            cartes.crediter(insc.eleve, [5_000, 2_500, 10_000][i % 3], libelle="Recharge au guichet", par=caissier,
                            moyen=["especes", "wave", "orange_money"][i % 3], reference="" if i % 3 == 0 else f"TX-DEMO-{i:03d}")
            if i % 2 == 0:
                m = cartes.debiter(insc.eleve, repas.prix + jus.prix, type_=Mouvement.Type.ACHAT,
                                   libelle="Cantine : Repas du midi, Jus de bissap", reference=f"pdv-{pdv.pk}", par=caissier, caisse=ecole_caisse)
                Vente.objects.create(point_de_vente=pdv, eleve=insc.eleve, montant=m.montant * -1, mouvement=m, par=caissier,
                                     lignes=[{"article": repas.pk, "nom": repas.nom, "prix": repas.prix, "quantite": 1},
                                             {"article": jus.pk, "nom": jus.nom, "prix": jus.prix, "quantite": 1}])

        # Activités : recettes au foyer des élèves (hors comptabilité de l'école)
        foyer = Caisse.objects.filter(code="foyer").first() or Caisse.objects.create(nom="Foyer des élèves", comptabilisee=False, code="foyer")
        soiree = Activite.objects.create(titre="Soirée culturelle de fin de trimestre", date=timezone.localdate() + timedelta(days=12),
                                         lieu="Cour de l'école", prix=1_000, places=200, caisse=foyer, cree_par=directeur,
                                         description="Théâtre, danse et chants préparés par les élèves.")
        Activite.objects.create(titre="Tournoi de football inter-classes", date=timezone.localdate() + timedelta(days=5),
                                lieu="Terrain municipal", prix=500, caisse=foyer, cree_par=directeur, niveaux=["4e", "3e"])
        for insc in inscriptions[:4]:
            billetterie.vendre(soiree, par=caissier, eleve=insc.eleve, moyen="portefeuille")
        return True


# Devoirs annoncés, avec les chapitres à réviser (matière → programme)
PROGRAMMES = {"Mathématiques": "Fractions et nombres décimaux", "Français": "Le conte africain : lecture et expression écrite",
              "Anglais": "Present perfect, vocabulary of the family", "Histoire-Géographie": "Les grands empires du Soudan occidental",
              "Sciences de la vie et de la Terre": "La respiration", "Calcul": "Multiplication des nombres décimaux"}


def remplir_planification(ecole):
    """
    Planification de démonstration (idempotent) :
    - des devoirs placés sur les prochaines séances de l'emploi du temps (règles de conflit respectées) ;
    - le calendrier des compositions du lycée, calculé par le planificateur, sur les deux dernières semaines de la période.
    """
    from pedagogie import planification
    from pedagogie.models import Cours, Creneau, Evaluation, Periode

    with schema_context(ecole.schema_name):
        annee = AnneeScolaire.objects.filter(active=True).first()
        if not annee or Evaluation.objects.filter(heure_debut__isnull=False).exists():
            return False
        aujourd_hui = timezone.localdate()
        periodes = list(Periode.objects.filter(annee=annee).order_by("ordre"))
        if not periodes:
            return False
        # Devoirs : deux par classe dotée d'un emploi du temps
        for classe in Classe.objects.filter(annee=annee, cours__creneaux__isnull=False).distinct():
            for cours in Cours.objects.filter(classe=classe, creneaux__isnull=False).distinct().select_related("matiere")[:3]:
                s = planification.suggestions(cours, a_partir=aujourd_hui, semaines=3, nombre=1)
                if not s or not cours.enseignant_id:
                    continue
                s = s[0]
                periode = next((p for p in periodes if p.debut <= s["date"] <= p.fin), None)
                if periode:
                    Evaluation.objects.create(
                        cours=cours, periode=periode, type="devoir", titre=f"Devoir de {cours.matiere.nom.lower()}",
                        date=s["date"], heure_debut=s["heure_debut"], heure_fin=s["heure_fin"], salle=s["salle"],
                        programme=PROGRAMMES.get(cours.matiere.nom, ""), sur=20, creee_par=cours.enseignant)
        # Compositions du lycée : les deux dernières semaines de la période en cours (ou de la suivante si trop proche)
        periode = next((p for p in periodes if p.debut <= aujourd_hui <= p.fin and (p.fin - aujourd_hui).days >= 10), None) \
            or next((p for p in periodes if p.debut > aujourd_hui), periodes[-1])
        lycee = list(Classe.objects.filter(annee=annee, niveau__in=["Seconde", "Première", "Terminale"]))
        if lycee:
            # Fenêtre de deux semaines en fin de période, en évitant les vacances de fin d'année (23 déc. → 2 janv.)
            fin = periode.fin
            if date(fin.year if fin.month == 12 else fin.year - 1, 12, 23) <= fin <= date(fin.year if fin.month == 1 else fin.year + 1, 1, 2):
                fin = date(fin.year if fin.month == 12 else fin.year - 1, 12, 20)
            vacances = [date(y, 12, 23) + timedelta(days=i) for y in (fin.year - 1, fin.year) for i in range(11)]
            debut = fin - timedelta(days=13)
            if any(debut <= v <= fin for v in vacances):
                debut = fin - timedelta(days=24)  # la fenêtre enjambe les vacances : on l'élargit d'autant
            demande = planification.Demande(
                periode=periode, classes=lycee, debut=debut, fin=fin, jours_exclus=vacances,
                plages=[(planification._t("08:00"), planification._t("11:00")), (planification._t("11:30"), planification._t("13:30")),
                        (planification._t("15:00"), planification._t("17:00"))],
                max_par_jour=2, communes=True)
            r = planification.planifier(demande, limite=10.0)
            directeur = Utilisateur.objects.filter(role=Role.DIRECTEUR).first()
            if r["ok"] and directeur:
                planification.appliquer(periode, r["epreuves"], directeur)
        return True


def remplir_messages(ecole):
    """
    Boîte d'envoi de démonstration (idempotent) : reçus des derniers paiements, relances des impayés
    et un message d'absence, tels qu'ils partent automatiquement (ici en mode manuel : à envoyer via WhatsApp).
    """
    from finances.models import Paiement
    from messagerie import services
    from messagerie.models import Message
    from pedagogie.models import Absence

    with schema_context(ecole.schema_name):
        if Message.objects.exists():
            return False
        for p in Paiement.objects.filter(annule=False).select_related("inscription__eleve", "inscription__classe")[:6]:
            services.apres_paiement(p)
        for a in Absence.objects.filter(justifiee=False).select_related("inscription__eleve", "inscription__classe")[:3]:
            services.apres_absence(a)
        from scolarite.models import Inscription
        from finances.models import Echeance
        from django.utils import timezone
        en_retard = (Echeance.objects.filter(date_limite__lt=timezone.localdate()).avec_soldes().filter(reste__gt=0)
                     .values_list("inscription", flat=True).distinct()[:4])
        for insc in Inscription.objects.filter(pk__in=list(en_retard)).select_related("eleve", "classe"):
            services.relance(insc)
        return Message.objects.exists()


def remplir_vie_scolaire(ecole):
    """
    Sécurité des enfants, pour la démonstration (idempotent) : sur la famille du compte « parent », une tante autorisée
    à récupérer l'enfant, un dossier santé avec alerte, un passage à l'infirmerie, des mérites et un incident,
    une sortie enregistrée et un signalement anonyme en attente de traitement.
    """
    from scolarite.models import LienResponsable
    from viescolaire import services
    from viescolaire.models import DossierSante, PersonneAutorisee, Remise, VisiteInfirmerie

    with schema_context(ecole.schema_name):
        if DossierSante.objects.exists():
            return False
        directeur = Utilisateur.objects.filter(email="directeur@lycee-demo.sn").first()
        aminata = Eleve.objects.filter(prenom="Aminata", nom="Ndiaye").first()
        if not directeur or not aminata:
            return False
        babacar = Eleve.objects.filter(prenom="Babacar", nom="Ndour").first()

        DossierSante.objects.create(
            eleve=aminata, niveau="vital", alerte="Allergie à l'arachide : ne rien servir qui en contient",
            groupe_sanguin="O+", allergies="Arachide (réaction sévère), poussière", maladies="Asthme léger",
            traitements="Ventoline en cas de gêne respiratoire (dans le cartable)",
            conduite="En cas de gonflement ou de gêne pour respirer : appeler le 1515 et prévenir la mère immédiatement.",
            medecin="Dr Fall, 33 800 00 00", contact_urgence="Mame Diarra Ndiaye (mère)", maj_par=directeur)
        if babacar:
            DossierSante.objects.create(eleve=babacar, niveau="surveiller", alerte="Drépanocytose : le laisser boire et se reposer",
                                        maladies="Drépanocytose (forme AS suivie)", maj_par=directeur)
            babacar.sortie_autonome = False
            babacar.save(update_fields=["sortie_autonome"])

        PersonneAutorisee.objects.create(eleve=aminata, nom="Khady Ndiaye", lien="Tante", telephone="77 300 12 12",
                                         piece="1 234 1990 00123", ajoutee_par=directeur)
        PersonneAutorisee.objects.create(eleve=aminata, nom="Modou Sarr", lien="Chauffeur", telephone="70 400 22 33",
                                         valable_jusqu=timezone.localdate() + timedelta(days=30), ajoutee_par=directeur)

        visite = VisiteInfirmerie.objects.create(eleve=aminata, motif="Maux de tête après le sport", soins="Repos 20 minutes, eau",
                                                 suite="classe", parents_prevenus=True, par=directeur)
        services.apres_visite(visite, directeur)

        insc = Inscription.objects.filter(eleve=aminata, annee__active=True).select_related("eleve", "classe").first()
        if insc:
            for donnees in (
                {"nature": "merite", "categorie": "entraide", "gravite": 1, "description": "A aidé une camarade en mathématiques."},
                {"nature": "merite", "categorie": "travail", "gravite": 2, "description": "Meilleure note de la classe en composition."},
                {"nature": "incident", "categorie": "bavardage", "gravite": 1, "description": "Bavardages pendant le cours de français."},
            ):
                services.enregistrer_fait(insc, directeur, donnees)
        for autre in Inscription.objects.filter(annee__active=True, classe__nom="6e A").exclude(eleve=aminata).select_related("eleve", "classe")[:2]:
            services.enregistrer_fait(autre, directeur, {
                "nature": "incident", "categorie": "retards", "gravite": 2, "sanction": "",
                "description": "Troisième retard de la semaine, sans justification."})

        lien = LienResponsable.objects.filter(eleve=aminata, peut_recuperer=True).first()
        if lien and not Remise.objects.exists():
            services.remettre(aminata, directeur, "responsable", responsable=lien.responsable_id)

        services.deposer_signalement({
            "categorie": "harcelement", "lieu": "Cour de récréation, près du terrain",
            "texte": "Depuis deux semaines, un groupe d'élèves de 4e se moque d'un élève de 6e et lui prend son goûter."})
        return True


def remplir_gestion(ecole):
    """
    L'argent du promoteur, pour la démonstration (idempotent) : trois mois de dépenses, une grosse dépense en attente
    de validation, la petite caisse, les fiches du personnel (permanents et vacataires), une absence remplacée
    et la paie du mois dernier, en partie réglée.
    """
    from gestion import rh, services
    from gestion.models import ApproPetiteCaisse, BulletinPaie, Depense, Employe, JourSansCours

    with schema_context(ecole.schema_name):
        if Depense.objects.exists():
            return False
        directeur = Utilisateur.objects.filter(email="directeur@lycee-demo.sn").first()
        caissier = Utilisateur.objects.filter(email="caisse@lycee-demo.sn").first()
        if not directeur:
            return False
        jour = timezone.localdate()
        mois_dernier = (jour.replace(day=1) - timedelta(days=1)).replace(day=1)

        ApproPetiteCaisse.objects.create(montant=50_000, note="Dotation de la petite caisse", par=directeur)
        recurrentes = [("Loyer du bâtiment", "loyer", 350_000, "virement", "SCI Les Almadies", 2),
                       ("Facture d'électricité", "eau_electricite", 84_500, "wave", "SENELEC", 8),
                       ("Facture d'eau", "eau_electricite", 31_200, "wave", "SEN'EAU", 9),
                       ("Abonnement fibre", "telecom", 29_900, "orange_money", "Sonatel", 5)]
        for recul in (2, 1, 0):
            a, m = jour.year, jour.month - recul
            if m < 1:
                a, m = a - 1, m + 12
            for libelle, categorie, montant, moyen, fournisseur, quantieme in recurrentes:
                d = date(a, m, quantieme)
                if d <= jour:
                    services.enregistrer(directeur, {"libelle": libelle, "categorie": categorie, "montant": montant, "moyen": moyen,
                                                     "fournisseur": fournisseur, "date": d.isoformat(), "reference": f"F-{a}{m:02d}-{quantieme:02d}"})
        for libelle, categorie, montant, moyen, fournisseur, recul in (
                ("Rames de papier et craies", "fournitures", 18_500, "petite_caisse", "Papeterie Touba", 6),
                ("Réparation de la pompe à eau", "entretien", 12_000, "petite_caisse", "", 3),
                ("Produits d'entretien", "entretien", 7_500, "petite_caisse", "", 1),
                ("Manuels de mathématiques 6e", "pedagogie", 45_000, "especes", "Librairie Clairafrique", 12)):
            services.enregistrer(directeur, {"libelle": libelle, "categorie": categorie, "montant": montant, "moyen": moyen,
                                             "fournisseur": fournisseur, "date": (jour - timedelta(days=recul)).isoformat()})
        if caissier:  # au-delà du seuil : attend la validation de la direction
            services.enregistrer(caissier, {"libelle": "Vidéoprojecteur pour la salle polyvalente", "categorie": "equipement",
                                            "montant": 185_000, "moyen": "especes", "fournisseur": "Touba Informatique"})

        rh.synchroniser()
        fiches = {e.utilisateur.email: e for e in Employe.objects.exclude(utilisateur=None).select_related("utilisateur")}
        permanents = {"directeur@lycee-demo.sn": (450_000, 3, True), "caisse@lycee-demo.sn": (160_000, 1.5, False),
                      "surveillant@lycee-demo.sn": (110_000, 1, False), "prof@lycee-demo.sn": (240_000, 2.5, False)}
        for i, (email, e) in enumerate(sorted(fiches.items())):
            if email in permanents:
                e.salaire_base, e.parts, e.cadre = permanents[email]
                e.indemnite_transport, e.contrat = 20_000, "cdi"
            elif e.fonction == "Enseignant":
                e.contrat, e.taux_horaire = "vacataire", 3_500 + 500 * (i % 3)
                e.cumul_requis = i % 4 == 0
                if e.cumul_requis and i % 8 == 0:
                    e.cumul_reference, e.cumul_expire = "N° 0421/MFP/DGFP", jour + timedelta(days=200)
            else:
                e.salaire_base, e.indemnite_transport = 130_000, 15_000
            e.date_embauche = date(jour.year - 1 - i % 3, 10, 1)
            e.save()
        Employe.objects.create(prenom="Ousmane", nom="Ba", fonction="Gardien", contrat="cdi", salaire_base=75_000,
                               indemnite_transport=10_000, moyen_paiement="especes", date_embauche=date(jour.year - 3, 1, 15))
        JourSansCours.objects.create(debut=date(jour.year, 12, 24), fin=date(jour.year + 1, 1, 4), libelle="Vacances de Noël")

        vacataires = list(Employe.objects.filter(contrat="vacataire", utilisateur__cours__creneaux__isnull=False).distinct()[:2])
        if len(vacataires) == 2:
            for recul in range(3, 12):  # premier jour récent où le premier a cours
                d = jour - timedelta(days=recul)
                if d.month == jour.month and rh.heures_du_jour(vacataires[0], d):
                    rh.declarer_absence(directeur, {"employe": vacataires[0].pk, "date": d.isoformat(), "motif": "Maladie",
                                                    "justifiee": True, "remplacant": vacataires[1].pk})
                    break

        rh.preparer(mois_dernier)
        for n, b in enumerate(BulletinPaie.objects.filter(mois=mois_dernier, net__gt=0).select_related("employe")[:6]):
            rh.valider(b, directeur)
            if n < 4:
                especes = b.employe.moyen_paiement == "especes"
                rh.payer(b, directeur, "especes" if especes else "wave", "" if especes else f"TX-PAIE-{b.pk:04d}")
        return True


def remplir_ia(ecole):
    """
    Démo des outils d'aide (idempotent) : deux élèves de 6e A cumulent absences non justifiées et retards
    (alerte de décrochage), et les appréciations de la 1re période sont proposées par règles, à relire.
    """
    from datetime import timedelta

    from ia import appreciations
    from pedagogie.models import Absence, Appreciation, Periode

    with schema_context(ecole.schema_name):
        if Appreciation.objects.exists():
            return False
        annee = AnneeScolaire.objects.filter(active=True).first()
        classe = Classe.objects.filter(annee=annee, nom="6e A").first() if annee else None
        periode = Periode.objects.filter(annee=annee, ordre=1).first() if annee else None
        if not classe or not periode:
            return False
        surv = Utilisateur.objects.filter(email="surveillant@lycee-demo.sn").first() or Utilisateur.objects.filter(
            role=Role.DIRECTEUR).first()
        auj = timezone.localdate()
        inscs = list(Inscription.objects.filter(classe=classe, statut=Inscription.Statut.ACTIVE).order_by("pk"))
        for insc, jours in ((inscs[-1], (2, 5, 9, 13)), (inscs[-2], (3, 6, 10, 17))) if len(inscs) >= 2 else ():
            for j in jours:
                Absence.objects.get_or_create(inscription=insc, date=auj - timedelta(days=j), creneau="matin",
                                              defaults={"type": "absence", "saisie_par": surv})
            for j in (1, 4, 8, 11):
                Absence.objects.get_or_create(inscription=insc, date=auj - timedelta(days=j), creneau="apres_midi",
                                              defaults={"type": "retard", "saisie_par": surv})
        textes, source = appreciations.proposer(classe, periode, avec_ia=False)
        for insc, texte in textes.items():
            Appreciation.objects.create(inscription_id=insc, periode=periode, texte=texte, source=source)
        return True


# --- Volume de démonstration : une école « pleine » pour tester listes, moyennes, impayés et tableaux de bord ---
PRENOMS_F = ["Aïssatou", "Adama", "Astou", "Bineta", "Coumba", "Diarra", "Dieynaba", "Fatoumata", "Khadija", "Marème",
             "Mame Diarra", "Maïmouna", "Ndèye Fatou", "Ndeye Astou", "Oumou", "Penda", "Ramatoulaye", "Rokhaya", "Safiétou",
             "Sokhna", "Soda", "Yacine", "Yaye Fatou", "Nafissatou", "Arame", "Kiné", "Fama", "Aby", "Mbayang", "Thioro"]
PRENOMS_M = ["Abdoulaye", "Alioune", "Amadou", "Assane", "Bamba", "Birame", "Cheikh Tidiane", "El Hadji", "Fallou", "Idrissa",
             "Ismaïla", "Lamine", "Malick", "Mamadou Lamine", "Modou", "Mouhamed", "Ndiaga", "Omar", "Papa Malick", "Saliou",
             "Serigne", "Souleymane", "Thierno", "Youssou", "Aliou", "Boubacar", "Daouda", "Elimane", "Matar", "Moustapha"]
NOMS = ["Ba", "Badji", "Bâ", "Camara", "Cissé", "Coly", "Dème", "Diagne", "Diakhaté", "Diallo", "Diatta", "Dieng", "Diop",
        "Diouf", "Faye", "Fall", "Gaye", "Gning", "Gueye", "Kâ", "Kane", "Lô", "Mané", "Mbaye", "Mbengue", "Ndao", "Ndiaye",
        "Ndour", "Niang", "Sall", "Samb", "Sané", "Sarr", "Seck", "Sène", "Sow", "Sy", "Sylla", "Thiam", "Touré", "Wade"]
QUARTIERS = ["Grand Yoff", "Parcelles Assainies", "Médina", "Liberté 6", "Sicap Baobab", "HLM Grand Médine", "Ouakam",
             "Yoff", "Pikine", "Guédiawaye", "Point E", "Fass", "Colobane", "Mermoz", "Sacré-Cœur", "Keur Massar"]
PROFESSIONS = ["Commerçant(e)", "Enseignant(e)", "Chauffeur", "Infirmier(ère)", "Fonctionnaire", "Couturier(ère)",
               "Mécanicien", "Comptable", "Ménagère", "Maçon", "Agent de sécurité", "Pêcheur", "Banquier(ère)", "Gérant(e)"]
EFFECTIFS = {"CM2": 28, "6e": 34, "5e": 32, "4e": 30, "3e": 31, "Seconde": 27, "Première": 24, "Terminale": 22}
AGE = {"CM2": 11, "6e": 12, "5e": 13, "4e": 14, "3e": 15, "Seconde": 16, "Première": 17, "Terminale": 18}


def _jours_ouvres(debut, fin):
    j, sortie = debut, []
    while j <= fin:
        if j.weekday() < 5 and not (date(j.year, 12, 23) <= j or j <= date(j.year, 1, 2)):
            sortie.append(j)
        j += timedelta(days=1)
    return sortie


def _a(jour, heure, minute=0):
    from datetime import datetime, time
    return timezone.make_aware(datetime.combine(jour, time(heure, minute)))


def remplir_volume(ecole):
    """
    Remplit toutes les classes (≈ 250 élèves de plus) avec familles, échéances, paiements étalés depuis la rentrée
    (à jour, en retard, rien payé), notes des devoirs du 1er trimestre, absences et retards, passages au portail
    et achats à la cantine. Idempotent : ne fait rien si l'école compte déjà 100 élèves.
    """
    import random
    from unittest import mock

    from django.db import transaction

    from carte import services as cartes
    from carte.models import Article, Mouvement, Passage, PointDeVente, Vente
    from finances.models import Caisse, Echeance, Paiement
    from finances.services import souscrire
    from pedagogie import services
    from pedagogie.models import Absence, Cours, Evaluation, Periode
    from scolarite.models import LienResponsable, Responsable

    with schema_context(ecole.schema_name):
        annee = AnneeScolaire.objects.filter(active=True).first()
        if not annee or Eleve.objects.count() >= 100 or not Cours.objects.exists():
            return False
        hasard = random.Random(1960)
        auj = timezone.localdate()
        maintenant = timezone.now()
        directeur = Utilisateur.objects.filter(role=Role.DIRECTEUR).first()
        caissier = Utilisateur.objects.filter(email="caisse@lycee-demo.sn").first() or directeur
        surv = Utilisateur.objects.filter(email="surveillant@lycee-demo.sn").first() or directeur
        an = annee.debut.year
        numero = Eleve.objects.count() + 1
        nouveaux = []

        # Pas de reçu WhatsApp pour des centaines de paiements fictifs : la boîte d'envoi reste lisible
        with transaction.atomic(), mock.patch("messagerie.services.apres_paiement"), \
                mock.patch("messagerie.services.apres_absence"):
            cantine = Frais.objects.filter(annee=annee, categorie="cantine").first()
            transport = Frais.objects.filter(annee=annee, categorie="transport").first()
            for classe in Classe.objects.filter(annee=annee).order_by("id"):
                cible = EFFECTIFS.get(classe.niveau, 25)
                for _ in range(max(0, cible - classe.inscriptions.count())):
                    sexe = "F" if hasard.random() < 0.51 else "M"
                    nom = hasard.choice(NOMS)
                    eleve = Eleve.objects.create(
                        matricule=f"{an}-{numero:03d}", prenom=hasard.choice(PRENOMS_F if sexe == "F" else PRENOMS_M), nom=nom,
                        sexe=sexe, date_naissance=date(an - AGE.get(classe.niveau, 14) - hasard.choice((0, 0, 0, 1)),
                                                       hasard.randint(1, 12), hasard.randint(1, 28)),
                        lieu_naissance=hasard.choice(["Dakar", "Dakar", "Dakar", "Thiès", "Kaolack", "Saint-Louis", "Ziguinchor", "Touba"]),
                        adresse=hasard.choice(QUARTIERS), date_entree=annee.debut if hasard.random() < 0.3 else None,
                        telephone_parent=f"7{hasard.choice('7865')} {hasard.randint(100, 999)} {hasard.randint(10, 99)} {hasard.randint(10, 99)}",
                        classe=classe)
                    numero += 1
                    lien = hasard.choice(["pere", "mere", "mere"])
                    parent = Responsable.objects.create(
                        prenom=hasard.choice(PRENOMS_M if lien == "pere" else PRENOMS_F),
                        nom=nom if lien == "pere" else hasard.choice(NOMS), telephone=eleve.telephone_parent,
                        profession=hasard.choice(PROFESSIONS), adresse=eleve.adresse)
                    LienResponsable.objects.create(eleve=eleve, responsable=parent, lien=lien, contact_principal=True)
                    reduction = hasard.random() < 0.06
                    insc = Inscription.objects.create(eleve=eleve, classe=classe, reduction_pct=50 if reduction else 0,
                                                      motif_reduction="Fratrie" if reduction else "")
                    generer_echeances(insc)
                    if cantine and hasard.random() < 0.35:
                        souscrire(insc, cantine, par=directeur)
                    if transport and hasard.random() < 0.2:
                        souscrire(insc, transport, par=directeur)
                    nouveaux.append(insc)

            if not nouveaux:
                return False  # toutes les classes sont déjà pleines : rien à ajouter

            # Paiements : 55 % à jour, 30 % en retard d'un ou deux mois, 15 % n'ont rien versé
            for insc in nouveaux:
                profil = hasard.random()
                if profil >= 0.85:
                    continue
                dues = list(Echeance.objects.filter(inscription=insc, date_limite__lte=auj).avec_soldes()
                            .filter(reste__gt=0).order_by("date_limite", "id"))
                if profil >= 0.55:
                    dues = dues[:max(1, len(dues) - hasard.choice((1, 2, 3)))]
                for e in dues:
                    moyen = hasard.choice(["especes", "especes", "wave", "wave", "orange_money"])
                    p = encaisser(insc, montant=e.reste, moyen=moyen, encaisse_par=caissier, echeances=[e.pk],
                                  reference="" if moyen == "especes" else f"TX{hasard.randint(10**7, 10**8 - 1)}")
                    jour = min(auj, max(annee.debut, e.date_limite - timedelta(days=hasard.randint(-4, 8))))
                    Paiement.objects.filter(pk=p.pk).update(encaisse_le=min(maintenant, _a(jour, hasard.randint(8, 16), hasard.randint(0, 59))))

            # Notes : deux devoirs passés du 1er trimestre dans chaque cours ; niveau propre à chaque élève
            t1 = Periode.objects.filter(annee=annee, ordre=1).first()
            niveau = {}
            if t1:
                dates = [d for d in (date(an, 10, 24), date(an, 11, 21)) if d <= auj]
                for cours in Cours.objects.filter(classe__annee=annee).select_related("classe", "matiere", "enseignant"):
                    if services.est_verrouille(cours.classe, t1):
                        continue  # conseil de classe tenu : les notes de la période sont figées
                    inscs = list(Inscription.objects.filter(classe=cours.classe, statut=Inscription.Statut.ACTIVE))
                    sur = cours.classe.bareme
                    evals = list(Evaluation.objects.filter(cours=cours, periode=t1, date__lte=auj))
                    for k, d in enumerate(dates[len(evals):] if len(evals) < len(dates) else [], start=len(evals) + 1):
                        evals.append(Evaluation.objects.create(cours=cours, periode=t1, type="devoir", titre=f"Devoir n°{k}",
                                                               date=d, sur=sur, creee_par=cours.enseignant or directeur))
                    for ev in evals:
                        deja = set(ev.notes.values_list("inscription_id", flat=True))
                        saisies = []
                        for i in inscs:
                            if i.pk in deja:
                                continue
                            base = niveau.setdefault(i.pk, hasard.gauss(11.5, 2.8))
                            if hasard.random() < 0.03:
                                saisies.append({"inscription": i.pk, "absent": True})
                                continue
                            v = min(20, max(1.5, hasard.gauss(base, 2.6))) * ev.sur / 20
                            saisies.append({"inscription": i.pk, "valeur": round(v * 4) / 4})
                        if saisies:
                            services.enregistrer_notes(ev, saisies, cours.enseignant or directeur)

            # Absences et retards depuis la rentrée (quelques élèves très absents, la plupart presque jamais)
            jours = _jours_ouvres(max(annee.debut, date(an, 10, 5)), auj - timedelta(days=1))
            absences = []
            for insc in nouveaux:
                r = hasard.random()
                n = 0 if r < 0.45 else hasard.randint(1, 3) if r < 0.85 else hasard.randint(4, 9)
                for d in hasard.sample(jours, min(n, len(jours))):
                    retard = hasard.random() < 0.3
                    justifiee = not retard and hasard.random() < 0.4
                    absences.append(Absence(inscription=insc, date=d, creneau=hasard.choice(["matin", "apres_midi"]),
                                            type="retard" if retard else "absence", justifiee=justifiee,
                                            motif=hasard.choice(["Maladie", "Événement familial", "Rendez-vous médical"]) if justifiee else "",
                                            saisie_par=surv))
            Absence.objects.bulk_create(absences, ignore_conflicts=True)

            # Passages au portail sur les 5 derniers jours d'école
            actifs = list(Inscription.objects.filter(annee=annee, statut=Inscription.Statut.ACTIVE).select_related("eleve"))
            en_retard = set(Echeance.objects.filter(inscription__annee=annee, date_limite__lt=auj - timedelta(days=30))
                            .avec_soldes().filter(reste__gt=0).values_list("inscription__eleve_id", flat=True))
            for d in [j for j in _jours_ouvres(auj - timedelta(days=9), auj) if j.weekday() < 5][-5:]:
                lot = []
                for insc in actifs:
                    if hasard.random() < 0.06:
                        continue  # absent ce jour-là
                    refuse = insc.eleve_id in en_retard and hasard.random() < 0.5
                    lot.append(Passage(eleve=insc.eleve, lieu="Portail", autorise=not refuse, par=surv,
                                       motifs=["Retard de paiement : plus d'un mois."] if refuse else []))
                crees = Passage.objects.bulk_create(lot)
                heure = _a(d, 7, 20) if d < auj else min(maintenant, _a(d, 7, 20))
                Passage.objects.filter(pk__in=[p.pk for p in crees]).update(le=heure)

            # Porte-monnaie : recharges et repas du midi aujourd'hui
            pdv = PointDeVente.objects.filter(nom="Cantine").first()
            repas = Article.objects.filter(point_de_vente=pdv, nom="Repas du midi").first() if pdv else None
            for k, insc in enumerate(hasard.sample(nouveaux, min(60, len(nouveaux)))):
                cartes.crediter(insc.eleve, hasard.choice([2_000, 5_000, 5_000, 10_000]), libelle="Recharge au guichet",
                                par=caissier, moyen=hasard.choice(["especes", "wave", "orange_money"]))
                if repas and k % 2 == 0:
                    m = cartes.debiter(insc.eleve, repas.prix, type_=Mouvement.Type.ACHAT, libelle="Cantine : Repas du midi",
                                       reference=f"pdv-{pdv.pk}", par=caissier, caisse=Caisse.de_l_ecole())
                    Vente.objects.create(point_de_vente=pdv, eleve=insc.eleve, montant=-m.montant, mouvement=m, par=caissier,
                                         lignes=[{"article": repas.pk, "nom": repas.nom, "prix": repas.prix, "quantite": 1}])
        return True


def remplir_transport(ecole):
    """
    Transport scolaire, pour la démonstration (idempotent) : deux lignes de Dakar avec leurs arrêts, un compte chauffeur,
    les élèves abonnés répartis sur les arrêts (quelques-uns restent à affecter) et le ramassage de ce matin déjà fait.
    """
    from datetime import time

    from django.db import transaction
    from unittest import mock

    from comptes.models import RoleEcole
    from finances.models import Souscription
    from transport import services
    from transport.models import Affectation, Arret, Ligne

    # Tout ou rien (pas de démo à moitié chargée), et aucun message réel aux parents fictifs : le bouchon englobe
    # la transaction, car les notifications partent à sa validation.
    with schema_context(ecole.schema_name), mock.patch("transport.services.notifier"), transaction.atomic():
        if Ligne.objects.exists():
            return False
        directeur = Utilisateur.objects.filter(role=Role.DIRECTEUR).first()
        role = RoleEcole.objects.filter(nom="Chauffeur / accompagnateur").first()
        chauffeur = Utilisateur.objects.filter(email="chauffeur@lycee-demo.sn").first() or Utilisateur.objects.create_user(
            "chauffeur@lycee-demo.sn", "Demo-Nexus-2026", prenom="Babacar", nom="Gning", role=Role.PERSONNEL, role_ecole=role)
        trajets = {
            "Ligne Nord": ("Car 1 (30 places)", "DK-4521-AB", 30, chauffeur, [
                ("Parcelles Assainies U15", time(6, 40), time(17, 55), 14.7645, -17.4140),
                ("Grand Yoff, station Shell", time(6, 55), time(17, 40), 14.7370, -17.4480),
                ("Liberté 6, rond-point", time(7, 10), time(17, 25), 14.7247, -17.4622),
                ("Sacré-Cœur 3, pharmacie", time(7, 20), time(17, 15), 14.7130, -17.4680)]),
            "Ligne Corniche": ("Minibus 2 (18 places)", "DK-7730-C", 18, None, [
                ("Ngor, village", time(6, 45), time(17, 50), 14.7480, -17.5150),
                ("Mamelles, phare", time(6, 55), time(17, 40), 14.7260, -17.5000),
                ("Ouakam, cité Assemblée", time(7, 5), time(17, 30), 14.7240, -17.4900),
                ("Fann Résidence", time(7, 20), time(17, 15), 14.6950, -17.4680)]),
        }
        arrets = []
        for nom, (vehicule, immat, places, conducteur, etapes) in trajets.items():
            ligne = Ligne.objects.create(nom=nom, vehicule=vehicule, immatriculation=immat, places=places,
                                         chauffeur=conducteur, telephone="77 555 01 0" + str(len(arrets) // 4 + 1))
            arrets += [Arret.objects.create(ligne=ligne, nom=n, ordre=k, heure_matin=hm, heure_soir=hs, latitude=la, longitude=lo)
                       for k, (n, hm, hs, la, lo) in enumerate(etapes)]
        abonnes = list(Inscription.objects.filter(annee__active=True, statut=Inscription.Statut.ACTIVE,
                                                  pk__in=Souscription.objects.filter(frais__categorie="transport", fin__isnull=True)
                                                  .values("inscription")).order_by("pk")[:40])
        enfant = Inscription.objects.filter(annee__active=True, eleve__liens__responsable__utilisateur__email="parent@lycee-demo.sn").first()
        if enfant and enfant not in abonnes:
            abonnes.insert(0, enfant)
        for k, insc in enumerate(abonnes[:-3] if len(abonnes) > 6 else abonnes):
            arret = arrets[2] if insc == enfant else arrets[k % len(arrets)]
            Affectation.objects.create(inscription=insc, arret=arret, par=directeur,
                                       sens="matin" if k % 9 == 8 else "aller_retour")
        # Le ramassage de ce matin sur la Ligne Nord : fait, un élève absent à son arrêt, tout le monde arrivé
        nord = Ligne.objects.get(nom="Ligne Nord")
        trajet, _ = services.demarrer(nord, "matin", chauffeur)
        eleves = [a.inscription.eleve for a in services.affectations(nord, "matin")]
        for k, e in enumerate(eleves):
            services.pointer(trajet, e, chauffeur, type_="absent" if k == 3 and e != getattr(enfant, "eleve", None) else None,
                             manuel=k % 4 == 0)
        services.arrivee_ecole(trajet, chauffeur)
        services.terminer(trajet, chauffeur, car_verifie=True)
        return True


def remplir_etudes(ecole):
    """
    Cahier de textes et examens blancs, pour la démonstration (idempotent) : quelques séances par cours dans la classe
    de l'enfant du parent de démonstration, un examen blanc corrigé et publié, un autre en préparation.
    """
    import random
    from unittest import mock

    from django.db import transaction

    from etudes import services
    from etudes.models import Epreuve, NoteExamen, SalleExamen, Seance, SessionExamen
    from pedagogie.models import Cours

    LECONS = [("Révision du chapitre précédent et correction des exercices", "Terminer les exercices 3 à 6 de la fiche"),
              ("Nouvelle leçon : cours, exemples au tableau et exercices d'application", "Apprendre la leçon ; exercices 1 et 2 page suivante"),
              ("Travaux dirigés en groupes, puis mise en commun", ""),
              ("Interrogation écrite de vingt minutes, puis suite du cours", "Relire le cours pour la prochaine séance")]
    with schema_context(ecole.schema_name), mock.patch("messagerie.services.notifier"), transaction.atomic():
        if Seance.objects.exists() or SessionExamen.objects.exists():
            return False
        annee = AnneeScolaire.objects.filter(active=True).first()
        directeur = Utilisateur.objects.filter(role=Role.DIRECTEUR).first()
        if annee is None or directeur is None:
            return False
        enfant = Inscription.objects.filter(annee=annee, eleve__liens__responsable__utilisateur__email="parent@lycee-demo.sn").first()
        classe = enfant.classe if enfant else Classe.objects.filter(annee=annee).first()
        if classe is None:
            return False
        hasard = random.Random(7)
        aujourd_hui = timezone.localdate()
        for cours in Cours.objects.filter(classe=classe).select_related("enseignant"):
            for k, (contenu, devoirs) in enumerate(LECONS[: 2 + cours.pk % 3]):
                jour = aujourd_hui - timedelta(days=2 + 3 * k + cours.pk % 2)
                Seance.objects.create(cours=cours, date=jour, contenu=contenu, devoirs=devoirs if k < 2 else "",
                                      pour_le=aujourd_hui + timedelta(days=2 + k) if devoirs and k < 2 else None,
                                      par=cours.enseignant or directeur,
                                      vise_par=directeur if k >= 2 else None, vise_le=timezone.now() if k >= 2 else None)
        # Un examen blanc terminé pour la classe de l'enfant
        s = SessionExamen.objects.create(annee=annee, nom=f"Examen blanc du 1er trimestre – {classe.nom}", type="autre", cree_par=directeur)
        s.classes.set([classe])
        vues = {}
        for c in Cours.objects.filter(classe=classe):
            vues.setdefault(c.matiere_id, c.coefficient)
        for k, (matiere, coef) in enumerate(list(vues.items())[:6]):
            Epreuve.objects.create(session=s, matiere_id=matiere, coefficient=coef, date=aujourd_hui - timedelta(days=12 - k // 2),
                                   heure_debut=timezone.datetime(2000, 1, 1, 8 if k % 2 == 0 else 11).time())
        SalleExamen.objects.create(session=s, nom="Salle 1", places=30, surveillants="M. Diop, Mme Sarr")
        SalleExamen.objects.create(session=s, nom="Salle 2", places=30, surveillants="M. Faye")
        services.placer(s)
        for c in s.candidats.all():
            niveau = hasard.uniform(6, 16)
            for e in s.epreuves.all():
                absent = hasard.random() < 0.02
                NoteExamen.objects.create(epreuve=e, candidat=c, absent=absent, saisie_par=directeur,
                                          valeur=None if absent else round(min(20, max(1, hasard.gauss(niveau, 2.5))) * 2) / 2)
        if s.epreuves.exists() and s.candidats.exists():
            services.publier(s, directeur)
        # Un autre en préparation : les classes d'examen s'il y en a
        cibles = list(Classe.objects.filter(annee=annee, niveau__in=["3e", "Tle", "Terminale"])[:3]) or list(Classe.objects.filter(annee=annee).exclude(pk=classe.pk)[:1])
        if cibles:
            p = SessionExamen.objects.create(annee=annee, nom="BFEM blanc de mars" if cibles[0].niveau == "3e" else "Examen blanc de mars",
                                             type="bfem" if cibles[0].niveau == "3e" else "autre", cree_par=directeur)
            p.classes.set(cibles)
            vues = {}
            for c in Cours.objects.filter(classe__in=cibles):
                vues.setdefault(c.matiere_id, c.coefficient)
            for k, (matiere, coef) in enumerate(vues.items()):
                Epreuve.objects.create(session=p, matiere_id=matiere, coefficient=coef, date=aujourd_hui + timedelta(days=20 + k // 2))
            SalleExamen.objects.create(session=p, nom="Salle A", places=25)
        return True


def remplir_admissions(ecole):
    """Préinscriptions en ligne, pour la démonstration (idempotent) : page ouverte et quelques demandes à traiter."""
    from admissions.models import Candidature, ReglagesAdmissions

    DEMANDES = [
        ("Khadija", "Diop", "F", date(2015, 3, 2), "École Les Poussins", "Mariama Diop", "mere", "771110001", "nouvelle", "Elle a une sœur en 5e."),
        ("Ibrahima", "Sy", "M", date(2014, 11, 20), "École Mame Diarra", "Ousmane Sy", "pere", "771110002", "nouvelle", ""),
        ("Astou", "Mbaye", "F", date(2012, 6, 9), "CEM Blaise Diagne", "Fatou Mbaye", "mere", "771110003", "contactee", "Nous déménageons à Sacré-Cœur en août."),
        ("Cheikh", "Gaye", "M", date(2011, 1, 15), "Collège Sainte-Marie", "Abdou Gaye", "tuteur", "771110004", "acceptee", ""),
        ("Ndèye", "Sarr", "F", date(2015, 9, 30), "", "Awa Sarr", "mere", "771110005", "attente", "Disponible pour le test d'entrée."),
    ]
    with schema_context(ecole.schema_name):
        if Candidature.objects.exists():
            return False
        niveaux = []
        for n in Classe.objects.filter(annee__active=True).exclude(niveau="").values_list("niveau", flat=True):
            if n not in niveaux:
                niveaux.append(n)
        if not niveaux:
            return False
        r = ReglagesAdmissions.actuels()
        r.ouvertes, r.message = True, "Rentrée 2027-2028 : test d'entrée le samedi 12 juin. Apportez l'extrait de naissance et le dernier bulletin."
        r.save()
        for k, (prenom, nom, sexe, naissance, origine, parent, lien, tel, statut, mot) in enumerate(DEMANDES):
            Candidature.objects.create(
                code=f"DEMO{k + 2}{'ABCDE'[k]}{k + 3}{'XYZKM'[k]}", prenom=prenom, nom=nom, sexe=sexe, date_naissance=naissance,
                niveau=niveaux[k % len(niveaux)], ecole_origine=origine, parent_nom=parent, parent_lien=lien,
                parent_telephone=tel, message=mot, statut=statut,
                reponse="Venez au secrétariat avec l'extrait de naissance et le dernier bulletin." if statut == "acceptee" else "")
        return True
