import { useEffect } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Calculator, DoorOpen, HeartPulse, Megaphone, Scale, Gauge, Wallet, ArrowLeftRight, Banknote, BookOpen, Building2, BookOpenCheck, CalendarCheck, CalendarDays, ClipboardList, CreditCard, FileText, GraduationCap, Home, Landmark, Layers, LockKeyhole, MessagesSquare, PartyPopper, ReceiptText, Repeat, ScanLine, ShieldCheck, Store, UserCheck, UsersRound, Bus, FileBadge, NotebookPen, Inbox, Network, Settings } from "lucide-react";
import { AlerteAnnee } from "@/components/AlerteAnnee";
import { Connexion } from "@/components/Connexion";
import { Layout, type Groupe } from "@/components/Layout";
import { HorsLigne } from "@/components/HorsLigne";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { appliquerCouleurs } from "@/lib/couleurs";
import { definirPays, ROLES } from "@/lib/format";
import type { Config } from "@/lib/types";
import { FamilleApp } from "@/famille/FamilleApp";
import { Accueil } from "@/pages/Accueil";
import { Activites } from "@/pages/Activites";
import { Cartes } from "@/pages/Cartes";
import { FinAnnee } from "@/pages/FinAnnee";
import { Controle } from "@/pages/Controle";
import { ImpressionCartes } from "@/pages/ImpressionCartes";
import { PointsDeVente } from "@/pages/PointsDeVente";
import { RapportCaisses } from "@/pages/RapportCaisses";
import { PointVente } from "@/pages/Vente";
import { Appel } from "@/pages/Appel";
import { Bulletin } from "@/pages/Bulletin";
import { Caisse } from "@/pages/Caisse";
import { Classes } from "@/pages/Classes";
import { Cours } from "@/pages/Cours";
import { EleveDetail } from "@/pages/EleveDetail";
import { Eleves } from "@/pages/Eleves";
import { EmploiDuTemps } from "@/pages/EmploiDuTemps";
import { GenerateurEDT } from "@/pages/GenerateurEDT";
import { GrilleFrais } from "@/pages/GrilleFrais";
import { Depenses } from "@/pages/Depenses";
import { BulletinPaie, Paie } from "@/pages/Paie";
import { PersonnelRH } from "@/pages/PersonnelRH";
import { Tresorerie } from "@/pages/Tresorerie";
import { Impayes } from "@/pages/Impayes";
import { Notes } from "@/pages/Notes";
import { Recu } from "@/pages/Recu";
import { Resultats } from "@/pages/Resultats";
import { Appreciations } from "@/pages/Appreciations";
import { ExportMinistere } from "@/pages/ExportMinistere";
import { Pilotage } from "@/pages/Pilotage";
import { GroupeScolaire } from "@/pages/GroupeScolaire";
import { Equipe } from "@/pages/Equipe";
import { ImportEleves } from "@/pages/ImportEleves";
import { Etablissement } from "@/pages/Etablissement";
import { CalendrierEvaluations } from "@/pages/CalendrierEvaluations";
import { PlanificateurCompositions } from "@/pages/PlanificateurCompositions";
import { Securite } from "@/pages/Securite";
import { Messages } from "@/pages/Messages";
import { Rapprochement } from "@/pages/Rapprochement";
import { Verification } from "@/pages/Verification";
import { ControleCaisse } from "@/pages/ControleCaisse";
import { Certificat } from "@/pages/Certificat";
import { ProtectionDonnees } from "@/pages/ProtectionDonnees";
import { VerificationCertificat } from "@/pages/VerificationCertificat";
import { Admissions, Preinscription } from "@/pages/Admissions";
import { Car } from "@/pages/Car";
import { CahierTextes } from "@/pages/CahierTextes";
import { Examens } from "@/pages/Examens";
import { Transport } from "@/pages/Transport";
import { Sorties } from "@/pages/Sorties";
import { Infirmerie } from "@/pages/Infirmerie";
import { Discipline } from "@/pages/Discipline";
import { Signalements, Signaler } from "@/pages/Signalements";
import { useLocation } from "react-router-dom";

export function EcoleApp() {
  const { moi, chargement, deconnecter, peut } = useAuth();
  const { pathname } = useLocation();
  const { data: config, isError } = useQuery({
    queryKey: ["config"],
    queryFn: () => api<Config>("/api/ecole/config"),
    staleTime: 5 * 60_000,
  });

  useEffect(() => {
    if (!config) return;
    appliquerCouleurs(config.couleur_primaire, config.couleur_secondaire);
    document.title = config.nom;
  }, [config]);

  // Vérification d'un bulletin par QR code : publique, sans connexion.
  if (pathname.startsWith("/verifier/")) return <Routes><Route path="/verifier/:code" element={<Verification />} /></Routes>;
  if (pathname.startsWith("/verifier-certificat/")) return <Routes><Route path="/verifier-certificat/:code" element={<VerificationCertificat />} /></Routes>;
  // Signalement anonyme : public, et jamais lié au compte éventuellement connecté sur cet appareil
  if (pathname === "/preinscription") return <Routes><Route path="/preinscription" element={<Preinscription />} /></Routes>;
  if (pathname === "/signaler") return <Routes><Route path="/signaler" element={<Signaler />} /></Routes>;
  if (isError) return <div className="grid min-h-dvh place-items-center p-6 text-center text-muted-foreground">Établissement introuvable.</div>;
  // Monnaie et indicatif du pays : fixés avant le premier affichage des montants
  if (config) definirPays(config);
  if (!config || chargement) return <div className="grid min-h-dvh place-items-center text-muted-foreground">Chargement…</div>;

  if (!moi) {
    return (
      <Connexion
        nom={config.nom}
        logo={config.logo_url || undefined}
        accroche="Toute la vie de l'école, au même endroit."
        points={[
          ["Inscrire", "les élèves et suivre leurs frais de scolarité"],
          ["Encaisser", "en espèces, Wave ou Orange Money, avec un reçu à chaque paiement"],
          ["Suivre", "les notes, les absences et les bulletins signés de chaque élève"],
        ]}
        pied={`${config.nom}${config.ville ? ` — ${config.ville}` : ""} · avec NexusEcole`}
      />
    );
  }

  // Parents et tuteurs : leur propre espace, limité aux élèves qui leur sont rattachés
  if (moi.role === "parent") return <FamilleApp config={config} />;

  const frais = config.modules.includes("frais");
  const notes = config.modules.includes("notes");
  const absences = config.modules.includes("absences");
  const carte = config.modules.includes("carte");
  const activites = config.modules.includes("activites");
  // Menu rangé par service, dans le même ordre que l'écran « Rôles et droits » :
  // ouvrir une rubrique à un agent, c'est lui donner les droits de cette rubrique.
  const groupes: Groupe[] = [
    {
      titre: "",
      liens: [{ vers: "/", libelle: "Aujourd'hui", icone: Home }],
    },
    {
      titre: "Pilotage", icone: Gauge,
      liens: [
        { vers: "/pilotage", libelle: "Tableau de bord", court: "Pilotage", icone: Gauge, visible: peut("pilotage.voir") || peut("journal.voir") },
        { vers: "/groupe", libelle: "Groupe scolaire", icone: Network, visible: !!config.groupe && moi.role === "directeur" },
        { vers: "/ministere", libelle: "Remontées au ministère", icone: Landmark, visible: peut("eleves.gerer") },
      ],
    },
    {
      titre: "Élèves et inscriptions", icone: GraduationCap,
      liens: [
        { vers: "/eleves", libelle: "Élèves", icone: GraduationCap, visible: peut("eleves.voir") },
        { vers: "/admissions", libelle: "Préinscriptions", icone: Inbox, visible: peut("admissions.traiter") },
        { vers: "/classes", libelle: "Classes et années", icone: Layers, visible: peut("eleves.voir") },
        { vers: "/fin-annee", libelle: "Passages et réinscriptions", icone: Repeat, visible: peut("notes.valider") || peut("inscriptions.gerer") },
        { vers: "/cartes", libelle: "Cartes scolaires (QR, NFC)", icone: CreditCard, visible: carte && peut("cartes.gerer") },
      ],
    },
    {
      titre: "Pédagogie", icone: BookOpen,
      liens: [
        { vers: "/notes", libelle: "Saisie des notes", court: "Notes", icone: ClipboardList, visible: notes && (peut("notes.saisir") || peut("notes.saisir_toutes")) },
        { vers: "/cahier-de-textes", libelle: "Cahier de textes", court: "Cahier", icone: NotebookPen, visible: notes && (peut("cahier.tenir") || peut("cahier.viser")) },
        { vers: "/evaluations", libelle: "Calendrier des évaluations", icone: CalendarCheck, visible: notes && peut("notes.voir") },
        { vers: "/examens", libelle: "Examens blancs", icone: FileBadge, visible: notes && (peut("examens.gerer") || peut("examens.noter")) },
        { vers: "/resultats", libelle: "Résultats et bulletins", icone: FileText, visible: notes && peut("notes.voir") },
        { vers: "/emploi-du-temps", libelle: "Emplois du temps", icone: CalendarDays, visible: notes && peut("eleves.voir") },
        { vers: "/cours", libelle: "Matières et professeurs", icone: BookOpenCheck, visible: notes && peut("scolarite.parametrer") },
      ],
    },
    {
      titre: "Vie scolaire", icone: UserCheck,
      liens: [
        { vers: "/appel", libelle: "Appel et absences", court: "Appel", icone: UserCheck, visible: absences && peut("absences.saisir") },
        { vers: "/controle", libelle: "Contrôle à l'entrée", court: "Contrôle", icone: ScanLine, visible: carte && peut("acces.controler") },
        { vers: "/sorties", libelle: "Sorties (remise des élèves)", court: "Sorties", icone: DoorOpen, visible: peut("sorties.controler") },
        { vers: "/discipline", libelle: "Discipline et mérites", court: "Discipline", icone: Scale, visible: peut("discipline.voir") },
        { vers: "/infirmerie", libelle: "Infirmerie", icone: HeartPulse, visible: peut("sante.voir") },
        { vers: "/signalements", libelle: "Signalements anonymes", icone: Megaphone, visible: peut("signalements.traiter") },
      ],
    },
    {
      titre: "Frais de scolarité", icone: Banknote,
      liens: [
        { vers: "/caisse", libelle: "Guichet", court: "Guichet", icone: Banknote, visible: frais && peut("frais.encaisser") },
        { vers: "/impayes", libelle: "Impayés et relances", court: "Impayés", icone: AlertTriangle, visible: frais && peut("frais.rapports") },
        { vers: "/recettes", libelle: "Recettes de la journée", court: "Recettes", icone: ReceiptText, visible: frais && peut("frais.rapports") },
        { vers: "/rapprochement", libelle: "Rapprochement Wave / OM", court: "Wave / OM", icone: ArrowLeftRight, visible: frais && peut("frais.encaisser") },
        { vers: "/controle-caisse", libelle: "Contrôle des caisses", icone: ShieldCheck, visible: frais && peut("caisse.superviser") },
        { vers: "/frais", libelle: "Grille des frais", icone: Wallet, visible: frais && peut("frais.voir") },
      ],
    },
    {
      titre: "Services annexes", icone: Store,
      liens: [
        { vers: "/vente", libelle: "Cantine et boutique", court: "Vente", icone: Store, visible: carte && peut("ventes.encaisser") },
        { vers: "/caisses", libelle: "Points de vente et guichets", icone: Store, visible: carte && peut("ventes.parametrer") },
        { vers: "/car", libelle: "Mon car", court: "Mon car", icone: Bus, visible: peut("transport.conduire") },
        { vers: "/transport", libelle: "Transport scolaire", court: "Transport", icone: Bus, visible: peut("transport.gerer") },
        { vers: "/activites", libelle: "Activités et sorties payantes", icone: PartyPopper, visible: activites && peut("activites.gerer") },
      ],
    },
    {
      titre: "Comptabilité et RH", icone: Calculator,
      liens: [
        { vers: "/tresorerie", libelle: "Trésorerie", icone: Scale, visible: peut("tresorerie.voir") },
        { vers: "/depenses", libelle: "Dépenses", icone: ReceiptText, visible: peut("depenses.saisir") || peut("depenses.valider") || peut("tresorerie.voir") },
        { vers: "/personnel-rh", libelle: "Personnel et vacations", icone: UsersRound, visible: peut("personnel.pointer") || peut("paie.gerer") },
        { vers: "/paie", libelle: "Paie", icone: Calculator, visible: peut("paie.gerer") },
      ],
    },
    {
      titre: "Administration", icone: Settings,
      liens: [
        { vers: "/equipe", libelle: "Utilisateurs et rôles", court: "Équipe", icone: UsersRound, visible: peut("utilisateurs.gerer") || peut("roles.gerer") },
        { vers: "/messages", libelle: "Messages aux familles", icone: MessagesSquare, visible: peut("messages.envoyer") },
        { vers: "/etablissement", libelle: "Établissement", icone: Building2, visible: peut("scolarite.parametrer") },
        { vers: "/securite", libelle: "Sécurité et données", icone: LockKeyhole, visible: peut("journal.voir") || peut("donnees.exporter") },
        { vers: "/donnees-personnelles", libelle: "Données personnelles (CDP)", icone: ShieldCheck, visible: peut("journal.voir") },
      ],
    },
  ];

  // Barre du bas (téléphone) : les quatre écrans du quotidien de ce rôle ; le reste est dans « Menu ».
  // Les chemins que la personne n'a pas le droit d'ouvrir sont sautés, d'où la liste de secours à la fin.
  const quotidien = peut("pilotage.voir") || peut("depenses.valider") ? ["/", "/pilotage", "/impayes", "/equipe"]
    : peut("frais.encaisser") ? ["/", "/impayes", "/recettes", "/rapprochement"]
    : moi.role === "enseignant" || peut("cahier.tenir") ? ["/", "/appel", "/notes", "/cahier-de-textes"]
    : ["/", "/controle", "/appel", "/sorties"];
  const bas = [...new Set([...quotidien, "/car", "/controle", "/sorties", "/vente", "/notes", "/appel", "/eleves", "/caisse", "/impayes"])];

  const lectureSeule = config.lecture_seule ? (
    <div className="no-print bg-alerte-soft px-4 py-2.5 text-center text-sm text-alerte">
      <BookOpen className="mr-1.5 inline size-4 align-[-3px]" />
      Abonnement suspendu : vos données restent consultables, mais les modifications sont bloquées jusqu'au règlement.
    </div>
  ) : undefined;

  return (
    <Routes>
      <Route path="/recus/:id" element={<Recu />} />
      <Route path="/paie/bulletins/:id" element={<BulletinPaie />} />
      <Route path="/bulletins/:id" element={<Bulletin />} />
      <Route path="/certificats/:id" element={<Certificat />} />
      <Route path="/cartes/impression" element={<ImpressionCartes />} />
      <Route
        element={
          <Layout
            groupes={groupes}
            bas={bas}
            marque={{ nom: config.nom, sousTitre: config.groupe || config.ville || "Espace établissement", logo: config.logo_url || undefined }}
            utilisateur={{ prenom: moi.prenom, nom: moi.nom || moi.email, detail: moi.role_nom || ROLES[moi.role] || moi.role }}
            deconnecter={deconnecter}
            bandeau={<><HorsLigne />{lectureSeule}<AlerteAnnee /></>}
          />
        }
      >
        {/* Un chauffeur n'a que son car : on l'y amène directement */}
        <Route index element={peut("transport.conduire") && !peut("eleves.voir") ? <Navigate to="/car" replace /> : <Accueil config={config} />} />
        <Route path="cahier-de-textes" element={<CahierTextes />} />
        <Route path="examens" element={<Examens />} />
        <Route path="admissions" element={<Admissions />} />
        <Route path="caisse" element={<Caisse config={config} />} />
        <Route path="impayes" element={<Impayes />} />
        <Route path="depenses" element={<Depenses />} />
        <Route path="personnel-rh" element={<PersonnelRH />} />
        <Route path="paie" element={<Paie />} />
        <Route path="tresorerie" element={<Tresorerie />} />
        <Route path="eleves" element={<Eleves />} />
        <Route path="eleves/import" element={<ImportEleves />} />
        <Route path="eleves/:id" element={<EleveDetail />} />
        <Route path="etablissement" element={<Etablissement />} />
        <Route path="classes" element={<Classes />} />
        <Route path="frais" element={<GrilleFrais />} />
        <Route path="notes" element={<Notes />} />
        <Route path="appel" element={<Appel />} />
        <Route path="evaluations" element={<CalendrierEvaluations />} />
        <Route path="evaluations/compositions" element={<PlanificateurCompositions />} />
        <Route path="resultats" element={<Resultats />} />
        <Route path="resultats/appreciations" element={<Appreciations />} />
        <Route path="ministere" element={<ExportMinistere />} />
        <Route path="pilotage" element={<Pilotage />} />
        <Route path="groupe" element={<GroupeScolaire />} />
        <Route path="equipe" element={<Equipe />} />
        <Route path="cours" element={<Cours />} />
        <Route path="emploi-du-temps" element={<EmploiDuTemps />} />
        <Route path="emploi-du-temps/generateur" element={<GenerateurEDT />} />
        <Route path="enseignants" element={<Navigate to="/equipe?onglet=enseignants" replace />} />
        <Route path="controle" element={<Controle />} />
        <Route path="fin-annee" element={<FinAnnee />} />
        <Route path="comptes" element={<Navigate to="/equipe?onglet=comptes" replace />} />
        <Route path="vente" element={<PointVente />} />
        <Route path="cartes" element={<Cartes />} />
        <Route path="activites" element={<Activites />} />
        <Route path="caisses" element={<PointsDeVente />} />
        <Route path="recettes" element={<RapportCaisses />} />
        <Route path="controle-caisse" element={<ControleCaisse />} />
        <Route path="sorties" element={<Sorties />} />
        <Route path="car" element={<Car />} />
        <Route path="transport" element={<Transport />} />
        <Route path="infirmerie" element={<Infirmerie />} />
        <Route path="discipline" element={<Discipline />} />
        <Route path="signalements" element={<Signalements />} />
        <Route path="donnees-personnelles" element={<ProtectionDonnees />} />
        <Route path="personnel" element={<Navigate to="/equipe?onglet=personnel" replace />} />
        <Route path="roles" element={<Navigate to="/equipe?onglet=roles" replace />} />
        <Route path="securite" element={<Securite />} />
        <Route path="messages" element={<Messages />} />
        <Route path="rapprochement" element={<Rapprochement />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
