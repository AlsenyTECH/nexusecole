import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, CalendarRange } from "lucide-react";
import { Ouverture, Squelette } from "@/components/design";
import { Button } from "@/components/ui/button";
import { Demarrage } from "@/components/Demarrage";
import { CarteAssistant, CarteDecrochage, CarteTresorerie } from "@/components/ia";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Config } from "@/lib/types";
import {
  AppelsParClasse, AuPortail, BandeArgent, BandeEcole, BandeEffectifs, ClassesASurveiller, DerniersRecus, EncaissementsSemaine,
  Guichet, MaCaisse, MaJournee, NotesASaisir, Parapheur, pl, Raccourcis, SansJustificatif,
} from "./accueil/blocs";
import type { DonneesAccueil } from "./accueil/types";

type Profil = "direction" | "economat" | "enseignant" | "viescolaire" | "general";
type Ecran = { a: DonneesAccueil; prenom: string; config: Config };

/**
 * Accueil : chaque rôle arrive sur son travail du moment.
 * Le serveur (/api/accueil) ne renvoie que les blocs auxquels la personne a droit ; ici on choisit
 * seulement dans quel ordre les montrer.
 */
export function Accueil({ config }: { config: Config }) {
  const { moi, peut } = useAuth();
  // Même clé que l'ancien tableau de bord : chaque encaissement ou inscription rafraîchit déjà cet écran.
  const { data: a } = useQuery({ queryKey: ["tableau-de-bord"], queryFn: () => api<DonneesAccueil>("/api/accueil") });
  if (!a || !moi) return <Squelette lignes={5} />;
  if (moi.role === "eleve") {
    return (
      <Ouverture titre={`Bonjour ${moi.prenom}`}
        texte={`Bienvenue dans l'espace de ${config.nom}. Tes notes, ton emploi du temps et ton cahier de textes arrivent bientôt ici ; en attendant, tes parents les suivent depuis leur espace.`} />
    );
  }

  const profil: Profil = peut("pilotage.voir") || peut("depenses.valider") ? "direction"
    : a.ma_caisse ? "economat"
    : a.ma_journee || moi.role === "enseignant" ? "enseignant"
    : a.presence && (peut("acces.controler") || peut("sorties.controler")) ? "viescolaire"
    : "general";
  const ecran = { a, prenom: moi.prenom, config };
  return (
    <div className="space-y-5 md:space-y-6">
      {{ direction: <Direction {...ecran} />, economat: <Economat {...ecran} />, enseignant: <Enseignant {...ecran} />,
        viescolaire: <VieScolaire {...ecran} />, general: <General {...ecran} /> }[profil]}
    </div>
  );
}

/** Direction : le parapheur d'abord, puis l'école en chiffres et les classes à surveiller. */
function Direction({ a, prenom, config }: Ecran) {
  const { peut } = useAuth();
  const n = a.parapheur?.total ?? 0;
  const demarrage = a.annee && peut("scolarite.parametrer") ? <Demarrage /> : null;
  return (
    <>
      <Ouverture
        titre={`Bonjour ${prenom}, ${n ? `${pl(n, "pièce attend", "pièces attendent")} votre signature` : "rien n'attend votre signature"}`}
        titreCourt={n ? `${pl(n, "pièce", "pièces")} à signer` : "Rien à signer"}
        texte="Vos agents font le travail dans leurs rubriques. Ce qui dépasse leurs droits arrive ici, dans votre parapheur." />

      {!a.annee && peut("scolarite.parametrer") ? (
        <Link to="/classes" className="group flex items-center gap-4 rounded-xl bg-alerte-soft p-4 text-alerte">
          <CalendarRange aria-hidden className="size-6 shrink-0" strokeWidth={1.8} />
          <div className="flex-1">
            <div className="font-bold">Commencez par l'année scolaire</div>
            <div className="text-sm">Créez l'année et ses classes, puis la grille des frais.</div>
          </div>
          <ArrowRight aria-hidden className="size-5 transition-transform group-hover:translate-x-1" />
        </Link>
      ) : null}
      {/* École qui démarre : les étapes de mise en place d'abord. Dès qu'une pièce attend, c'est elle qui passe devant. */}
      {!n ? demarrage : null}
      {a.parapheur ? <Parapheur p={a.parapheur} /> : null}
      {n ? demarrage : null}
      <h2 className="text-[17px] font-bold md:sr-only">L'école en ce moment</h2>
      <BandeEcole a={a} />

      {a.finances || peut("pilotage.voir") || peut("journal.voir") ? (
        <div className="grid items-start gap-5 md:gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.6fr)]">
          {a.finances ? <EncaissementsSemaine semaines={a.finances.semaines} /> : null}
          {peut("pilotage.voir") || peut("journal.voir") ? <ClassesASurveiller /> : null}
        </div>
      ) : null}

      {peut("journal.voir") ? <CarteAssistant /> : null}
      <div className="grid gap-5 md:gap-6 xl:grid-cols-2">
        {peut("notes.voir") ? <CarteDecrochage /> : null}
        {peut("frais.rapports") && config.modules.includes("frais") ? <CarteTresorerie /> : null}
      </div>
    </>
  );
}

/** Économat : le guichet. On cherche l'élève, on encaisse, on suit sa propre caisse. */
function Economat({ a }: Ecran) {
  const c = a.ma_caisse!;
  return (
    <>
      <Ouverture titre="Guichet" titreCourt="Encaisser"
        texte={`Cherchez l'élève, encaissez, remettez le reçu. ${c.nombre ? `${pl(c.nombre, "reçu")} à votre nom aujourd'hui.` : "Aucun reçu à votre nom pour l'instant."}`} />
      <div className="grid items-start gap-5 md:gap-6 lg:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)]">
        <div className="grid gap-5 md:gap-6">
          <Guichet />
          <DerniersRecus titre="Mes derniers reçus" paiements={c.derniers} vers="/caisse" />
        </div>
        <MaCaisse c={c} />
      </div>
      {a.finances ? <BandeArgent f={a.finances} /> : null}
      {a.parapheur ? <Parapheur p={a.parapheur} /> : null}
    </>
  );
}

/** Enseignant : sa journée de cours, puis ce qui reste à noter et à justifier. */
function Enseignant({ a, prenom }: Ecran) {
  const j = a.ma_journee;
  const n = j?.cours.length ?? 0;
  return (
    <>
      <Ouverture titre={`Bonjour ${prenom}, ${n ? `${pl(n, "cours", "cours")} aujourd'hui` : "pas de cours aujourd'hui"}`}
        titreCourt={n ? `${pl(n, "cours", "cours")} aujourd'hui` : "Pas de cours aujourd'hui"}
        texte="L'appel, les notes et le cahier de textes de vos classes partent d'ici." />
      {j ? <MaJournee j={j} /> : (
        <p className="rounded-xl border border-border bg-card p-4 text-muted-foreground">
          Aucun cours ne vous est encore attribué cette année. La direction les attribue dans « Matières et professeurs ».
        </p>
      )}
      <div className="grid items-start gap-5 md:gap-6 xl:grid-cols-2">
        {j ? <NotesASaisir j={j} /> : null}
        {a.sans_justificatif ? <SansJustificatif bloc={a.sans_justificatif} /> : null}
      </div>
      <BandeEffectifs a={a} />
    </>
  );
}

/** Vie scolaire : l'appel de la demi-journée, classe par classe, puis les absences à justifier et le portail. */
function VieScolaire({ a }: Ecran) {
  const p = a.presence!;
  const quand = p.creneau === "matin" ? "du matin" : "de l'après-midi";
  return (
    <>
      <Ouverture titre={`Appel ${quand} : ${p.appels_faits} ${p.appels_faits > 1 ? "classes" : "classe"} sur ${p.classes}`}
        titreCourt={`Appel : ${p.appels_faits} sur ${p.classes}`}
        texte={`${p.appels_faits ? `${pl(p.absents, "absent")}${a.sans_justificatif ? `, ${a.sans_justificatif.total} sans justificatif cette semaine` : ""}. ` : ""}Les classes dont l'appel reste à faire sont en tête. Les familles sont prévenues dès l'appel enregistré.`}>
        {a.portail ? <Button asChild variant="secondary" className="md:hidden"><Link to="/controle">Contrôler les cartes</Link></Button> : null}
      </Ouverture>
      <AppelsParClasse p={p} />
      <div className="grid items-start gap-5 md:gap-6 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        {a.sans_justificatif ? <SansJustificatif bloc={a.sans_justificatif} /> : null}
        {a.portail ? <AuPortail p={a.portail} /> : null}
      </div>
      {a.parapheur ? <Parapheur p={a.parapheur} /> : null}
    </>
  );
}

/** Autres rôles (secrétariat, rôles sur mesure) : ce qui attend, les effectifs, puis leurs rubriques. */
function General({ a, prenom, config }: Ecran) {
  const { peut } = useAuth();
  const n = a.parapheur?.total ?? 0;
  const liens = [
    { vers: "/eleves", libelle: "Élèves", detail: "Dossiers, familles et inscriptions", visible: peut("eleves.voir") },
    { vers: "/admissions", libelle: "Préinscriptions", detail: "Demandes reçues en ligne", visible: peut("admissions.traiter") },
    { vers: "/classes", libelle: "Classes et années", detail: "Effectifs classe par classe", visible: peut("eleves.voir") },
    { vers: "/cartes", libelle: "Cartes scolaires", detail: "Photos, impression, QR et NFC", visible: config.modules.includes("carte") && peut("cartes.gerer") },
    { vers: "/sorties", libelle: "Sorties", detail: "Remise des élèves aux personnes autorisées", visible: peut("sorties.controler") },
    { vers: "/messages", libelle: "Messages aux familles", detail: "WhatsApp et SMS envoyés", visible: peut("messages.envoyer") },
    { vers: "/resultats", libelle: "Résultats et bulletins", detail: "Moyennes, rangs, bulletins signés", visible: config.modules.includes("notes") && peut("notes.voir") },
    { vers: "/vente", libelle: "Cantine et boutique", detail: "Vendre par la carte de l'élève", visible: config.modules.includes("carte") && peut("ventes.encaisser") },
    { vers: "/transport", libelle: "Transport scolaire", detail: "Lignes, arrêts et suivi des cars", visible: peut("transport.gerer") },
  ].filter((l) => l.visible);
  return (
    <>
      <Ouverture titre={`Bonjour ${prenom}${n ? `, ${pl(n, "demande attend", "demandes attendent")} votre réponse` : ""}`}
        titreCourt={n ? `${pl(n, "demande", "demandes")} à traiter` : `Bonjour ${prenom}`}
        texte={`Votre espace de travail à ${config.nom}.`} />
      {a.parapheur && n ? <Parapheur p={a.parapheur} /> : null}
      <BandeEffectifs a={a} />
      {a.presence ? <AppelsParClasse p={a.presence} /> : null}
      {a.sans_justificatif ? <SansJustificatif bloc={a.sans_justificatif} /> : null}
      {a.finances ? <BandeArgent f={a.finances} /> : null}
      <Raccourcis liens={liens} />
    </>
  );
}
