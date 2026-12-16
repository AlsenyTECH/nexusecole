// Les blocs dont sont composés les écrans d'accueil. Chacun reçoit sa part de /api/accueil et sait
// s'afficher seul : les écrans par rôle (Accueil.tsx) ne font que les assembler dans le bon ordre.
import { useState, type FormEvent, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { toast } from "sonner";
import { Avatar, Carte, Champ, Chiffre, Chiffres, Pastille, Piece } from "@/components/design";
import { Encaissement } from "@/components/Encaissement";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { api, messageErreur, patch, post, type Page } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useTelephone } from "@/lib/ecran";
import { date, dateHeure, fcfa, pays } from "@/lib/format";
import { useRafraichir } from "@/lib/requetes";
import type { Inscription } from "@/lib/types";
import { cn, ouvrirDocument } from "@/lib/utils";
import { etat, SEUILS, type LigneClasse, type Mesure } from "@/pages/Pilotage";
import type {
  AbsenceAJustifier, DonneesAccueil, Finances, MaCaisse as MaCaisseT, MaJournee as MaJourneeT, PaiementRecent,
  Parapheur as ParapheurT, PieceDepense, Portail as PortailT, Presence,
} from "./types";

// ---------------------------------------------------------------------------------------------
// Petits outils d'écriture
// ---------------------------------------------------------------------------------------------
/** « 1 absent », « 3 absents ». */
export const pl = (n: number, mot: string, pluriel = `${mot}s`) => `${n} ${n > 1 ? pluriel : mot}`;
/** 0,957 → « 95,7 % ». */
export const pourcent = (x: number | null | undefined) =>
  x == null ? "—" : `${(x * 100).toFixed(1).replace(".", ",").replace(/,0$/, "")} %`;
const jourMois = (iso: string) => date(iso, { day: "numeric", month: "long" });
const heure = (h: string) => h.slice(0, 5).replace(":", " h ").replace(/ 00$/, "");
/** Date d'une absence → « Aujourd'hui », « Hier », « 3 jours ». */
function depuis(iso: string) {
  const jours = Math.round((new Date(new Date().toDateString()).getTime() - new Date(`${iso}T00:00:00`).getTime()) / 86_400_000);
  return jours <= 0 ? "Aujourd'hui" : jours === 1 ? "Hier" : `${jours} jours`;
}
const LIEN = "font-medium text-accent-foreground underline underline-offset-2 hover:no-underline";

// ---------------------------------------------------------------------------------------------
// Parapheur : ce qui attend une décision
// ---------------------------------------------------------------------------------------------
type Vue = { cle: string; service: string; titre: string; detail: string; vers: string; actions: ReactNode };

export function Parapheur({ p }: { p: ParapheurT }) {
  const { peut } = useAuth();
  const telephone = useTelephone();
  const rafraichir = useRafraichir();
  const [occupe, setOccupe] = useState<string | null>(null);
  const [refus, setRefus] = useState<PieceDepense | null>(null);
  const [motif, setMotif] = useState("");

  async function agir(cle: string, action: () => Promise<unknown>, message: string) {
    setOccupe(cle);
    try {
      await action();
      toast.success(message);
      rafraichir("tableau-de-bord", "depenses", "admissions", "tresorerie");
      return true;
    } catch (e) {
      toast.error(messageErreur(e));
      return false;
    } finally {
      setOccupe(null);
    }
  }
  async function refuser(e: FormEvent) {
    e.preventDefault();
    if (!refus) return;
    if (await agir(`depense-${refus.id}`, () => post(`/api/depenses/${refus.id}`, { accepter: false, motif }), "Dépense refusée")) {
      setRefus(null);
      setMotif("");
    }
  }

  const large = "min-h-12 flex-[2] md:min-h-11 md:flex-none";
  const etroit = "min-h-12 flex-1 md:min-h-11 md:flex-none";
  const pieces: Vue[] = [
    ...(p.depenses?.pieces ?? []).map((d): Vue => {
      const cle = `depense-${d.id}`;
      return {
        cle, service: "Comptabilité et RH", vers: "/depenses", titre: `Dépense\u00a0: ${d.libelle}`,
        detail: `${fcfa(d.montant)}${d.fournisseur ? `, ${d.fournisseur}` : ""}. Saisie par ${d.a_moi ? "vous" : d.saisie_par}, au-delà du seuil de validation.`,
        actions: d.a_moi ? <span className="text-sm text-muted-foreground">Une autre personne doit la valider : on ne signe pas sa propre dépense.</span> : (
          <>
            <Button className={large} disabled={occupe === cle} onClick={() => agir(cle, () => post(`/api/depenses/${d.id}`, { accepter: true }), "Dépense validée")}>Valider</Button>
            <Button variant="outline" className={etroit} disabled={occupe === cle} onClick={() => setRefus(d)}>Refuser</Button>
          </>
        ),
      };
    }),
    ...(p.annulations?.pieces ?? []).map((x): Vue => ({
      cle: `annulation-${x.id}`, service: "Frais de scolarité", vers: peut("caisse.superviser") ? "/controle-caisse" : "/caisse",
      titre: `Annulation du reçu ${x.numero_recu}`,
      detail: `${fcfa(x.montant)}, ${x.eleve}. Demandée par ${x.demandee_par || "le caissier"}${x.motif ? ` : ${x.motif}` : ""}.`,
      actions: <Button asChild variant="outline" className={large}><Link to={peut("caisse.superviser") ? "/controle-caisse" : "/caisse"}>Examiner</Link></Button>,
    })),
    ...(p.admissions?.pieces ?? []).map((c): Vue => {
      const cle = `admission-${c.id}`;
      return {
        cle, service: "Élèves et inscriptions", vers: "/admissions", titre: `Préinscription\u00a0: ${c.eleve}, ${c.niveau}`,
        detail: `Demande de ${c.parent}, reçue le ${jourMois(c.recue_le)}.`,
        actions: (
          <>
            <Button className={large} disabled={occupe === cle}
              onClick={() => agir(cle, () => patch(`/api/admissions/${c.id}`, { statut: "acceptee" }), "Préinscription acceptée")}>Accepter</Button>
            <Button asChild variant="outline" className={etroit}><Link to="/admissions">Ouvrir</Link></Button>
          </>
        ),
      };
    }),
    ...(p.signalements?.pieces ?? []).map((s): Vue => ({
      cle: `signalement-${s.id}`, service: "Vie scolaire", vers: "/signalements",
      titre: `Signalement anonyme\u00a0: ${s.categorie.toLowerCase()}`,
      detail: `Reçu le ${jourMois(s.recu_le)}. Le texte se lit dans la rubrique des signalements, à l'abri des regards.`,
      actions: <Button asChild className={large}><Link to="/signalements">Lire et traiter</Link></Button>,
    })),
  ];

  if (!pieces.length) {
    return (
      <Carte>
        <p className="text-muted-foreground">Rien n'attend votre décision. Ce qui dépasse les droits de vos agents arrivera ici.</p>
      </Carte>
    );
  }
  // Téléphone : la première pièce en entier, les suivantes en une ligne à ouvrir.
  const cartes = telephone ? pieces.slice(0, 1) : pieces;
  const lignes = telephone ? pieces.slice(1) : [];
  const ailleurs = p.total - pieces.length;
  return (
    <section aria-label="Parapheur" className="space-y-3">
      {/* Le nombre de colonnes suit le nombre de pièces : jamais une carte seule sur sa ligne. */}
      <div className={cn("grid gap-3 md:gap-4", cartes.length === 1 ? "md:max-w-[640px]"
        : cartes.length === 2 || cartes.length === 4 ? "md:grid-cols-2"
        : "md:grid-cols-2 md:max-xl:[&>*:last-child:nth-child(odd)]:col-span-2 xl:grid-cols-3")}>
        {cartes.map((v) => <Piece key={v.cle} service={v.service} titre={v.titre} detail={v.detail}>{v.actions}</Piece>)}
      </div>
      {lignes.map((v) => (
        <Link key={v.cle} to={v.vers} className="flex min-h-[52px] items-center gap-2.5 rounded-xl border border-border bg-card px-4">
          <span className="min-w-0 flex-1 truncate font-medium">{v.titre}</span>
          <span className="text-[13px] text-muted-foreground">Ouvrir</span>
        </Link>
      ))}
      {ailleurs > 0 ? <p className="text-sm text-muted-foreground">Et {pl(ailleurs, "autre pièce", "autres pièces")} dans leurs rubriques.</p> : null}

      <Dialog open={refus !== null} onOpenChange={(o) => { if (!o) { setRefus(null); setMotif(""); } }}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Refuser la dépense</DialogTitle>
            <DialogDescription>{refus ? `${refus.libelle}, ${fcfa(refus.montant)}. ` : ""}Le motif est transmis à la personne qui l'a saisie.</DialogDescription>
          </DialogHeader>
          <form onSubmit={refuser} className="space-y-4">
            <Champ label="Motif du refus"><Input id="motif-refus" autoFocus required minLength={5} value={motif} onChange={(e) => setMotif(e.target.value)} placeholder="ex. devis trop élevé, en demander un second" /></Champ>
            <DialogFooter>
              <Button type="button" variant="secondary" onClick={() => setRefus(null)}>Retour</Button>
              <Button type="submit" variant="destructive" disabled={motif.trim().length < 5 || occupe !== null}>Refuser la dépense</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </section>
  );
}

// ---------------------------------------------------------------------------------------------
// L'école en ce moment (bande de chiffres)
// ---------------------------------------------------------------------------------------------
const moment = (p: Presence) => (p.creneau === "matin" ? "ce matin" : "cet après-midi");

function CasePresence({ p }: { p: Presence }) {
  return (
    <Chiffre vers="/appel" libelle={`Présence ${moment(p)}`} valeur={pourcent(p.taux)}
      detail={p.appels_faits ? `${pl(p.absents, "absent")} sur ${pl(p.inscrits, "élève")}` : "Aucun appel fait pour l'instant"} />
  );
}

/** Direction : présence, argent du mois, impayés, cahiers de textes. */
export function BandeEcole({ a }: { a: DonneesAccueil }) {
  const mois = new Date().toLocaleDateString("fr-FR", { month: "long" });
  return (
    <Chiffres>
      {a.presence ? <CasePresence p={a.presence} /> : (
        <Chiffre vers="/eleves" libelle="Élèves inscrits" valeur={a.eleves_inscrits} detail={`${pl(a.classes, "classe")}, ${pl(a.filles, "fille")}`} />
      )}
      {a.finances ? (
        <Chiffre vers="/recettes" libelle={`Encaissé en ${mois}`} valeur={fcfa(a.finances.encaisse_mois)}
          detail={`dont ${fcfa(a.finances.encaisse_semaine)} cette semaine`} />
      ) : null}
      {a.finances ? (
        <Chiffre vers="/impayes" libelle="Impayés échus" valeur={fcfa(a.finances.impayes)} ton={a.finances.impayes ? "danger" : undefined}
          detail={`${pl(a.finances.familles_en_retard, "famille")} à relancer`} />
      ) : null}
      {a.cahiers ? (
        <Chiffre vers="/cahier-de-textes" libelle="Cahiers de textes à jour" valeur={a.cahiers.cours ? pourcent(a.cahiers.a_jour / a.cahiers.cours) : "—"}
          detail={a.cahiers.en_retard ? `${pl(a.cahiers.en_retard, "cours sans séance", "cours sans séance")} depuis 10 jours` : "Tous les cours ont une séance récente"} />
      ) : null}
      {a.presence && !a.finances ? (
        <Chiffre vers="/eleves" libelle="Élèves inscrits" valeur={a.eleves_inscrits} detail={`${pl(a.classes, "classe")}, ${pl(a.filles, "fille")}`} />
      ) : null}
    </Chiffres>
  );
}

/** Tout le monde : les effectifs que la personne voit (ses classes, ou toute l'école). */
export function BandeEffectifs({ a }: { a: DonneesAccueil }) {
  return (
    <Chiffres>
      <Chiffre vers="/eleves" libelle="Élèves" valeur={a.eleves_inscrits} detail={a.eleves_inscrits ? `dont ${pl(a.filles, "fille")}` : undefined} />
      <Chiffre libelle="Classes" valeur={a.classes} detail={a.annee ? `année ${a.annee}` : undefined} />
      {a.presence ? <CasePresence p={a.presence} /> : null}
      {a.presence ? (
        <Chiffre vers="/appel" libelle="Appels faits" valeur={`${a.presence.appels_faits} sur ${a.presence.classes}`}
          detail={a.presence.retards ? pl(a.presence.retards, "retard") : undefined} />
      ) : null}
    </Chiffres>
  );
}

/** Économat : l'argent de l'école, pour qui a le droit de voir les rapports. */
export function BandeArgent({ f }: { f: Finances }) {
  return (
    <Chiffres>
      <Chiffre vers="/recettes" libelle="Encaissé aujourd'hui" valeur={fcfa(f.encaisse_jour)} />
      <Chiffre vers="/recettes" libelle="Cette semaine" valeur={fcfa(f.encaisse_semaine)} detail={`${fcfa(f.encaisse_mois)} ce mois`} />
      <Chiffre vers="/impayes" libelle="Impayés échus" valeur={fcfa(f.impayes)} ton={f.impayes ? "danger" : undefined} />
      <Chiffre vers="/impayes" libelle="Familles en retard" valeur={f.familles_en_retard} detail="à relancer" />
    </Chiffres>
  );
}

// ---------------------------------------------------------------------------------------------
// Direction : encaissements par semaine et classes à surveiller
// ---------------------------------------------------------------------------------------------
export function EncaissementsSemaine({ semaines }: { semaines: Finances["semaines"] }) {
  const max = Math.max(1, ...semaines.map((s) => s.total));
  const milliers = (n: number) => Math.round(n / 1000).toLocaleString("fr-FR");
  const courante = semaines[semaines.length - 1];
  return (
    <Carte titre="Encaissements par semaine" className="gap-1.5"
      note={`Frais de scolarité, en milliers de ${pays.devise}. La semaine du ${jourMois(courante.debut)} est en cours.`}>
      <div role="img" className="flex h-[216px] items-end gap-2.5 border-b border-border pt-3 md:gap-3.5"
        aria-label={`Encaissements des ${semaines.length} dernières semaines : ${semaines.map((s) => `semaine du ${jourMois(s.debut)}, ${fcfa(s.total)}`).join(" ; ")}`}>
        {semaines.map((s, i) => (
          <div key={s.debut} className="flex min-w-0 flex-1 flex-col items-center gap-1.5">
            <div className="text-[13px] font-bold">{milliers(s.total)}</div>
            <div className={cn("w-full max-w-16 rounded-t-lg", i === semaines.length - 1 ? "bg-marque" : "bg-primary")}
              style={{ height: Math.max(2, Math.round((s.total / max) * 160)) }} />
          </div>
        ))}
      </div>
      <div aria-hidden className="flex gap-2.5 text-center text-[13px] text-muted-foreground md:gap-3.5">
        {semaines.map((s) => <div key={s.debut} className="min-w-0 flex-1">{date(s.debut, { day: "numeric", month: "short" })}</div>)}
      </div>
    </Carte>
  );
}

const ALERTES: Record<Mesure, [string, string]> = {
  recouvrement: ["Impayés élevés", "Impayés à suivre"],
  assiduite: ["Absences fréquentes", "Présence à suivre"],
  reussite: ["Résultats faibles", "Résultats à suivre"],
};
const MESURES = Object.keys(SEUILS) as Mesure[];

export function ClassesASurveiller() {
  const telephone = useTelephone();
  const { data } = useQuery({ queryKey: ["pilotage"], queryFn: () => api<{ classes: LigneClasse[]; finances: unknown | null }>("/api/pilotage") });
  const classes = (data?.classes ?? [])
    .map((c) => ({ c, alertes: MESURES.map((m) => [m, etat(m, c[m])] as const).filter(([, e]) => e === "faible" || e === "moyen") }))
    .filter((x) => x.alertes.length)
    .sort((x, y) => y.alertes.filter(([, e]) => e === "faible").length - x.alertes.filter(([, e]) => e === "faible").length || y.alertes.length - x.alertes.length)
    .slice(0, 6);
  const cellule = "border-b border-border px-3 py-3";
  return (
    <Carte titre="Classes à surveiller" action={<Link to="/pilotage" className={LIEN}>Toutes les classes</Link>}>
      {!data ? <p className="text-muted-foreground">Calcul en cours…</p> : !classes.length ? (
        <p className="text-muted-foreground">Aucune classe sous les seuils d'alerte : présence, frais et résultats sont dans les clous.</p>
      ) : telephone ? (
        <ul className="divide-y divide-border">
          {classes.map(({ c, alertes }) => (
            <li key={c.id} className="flex items-center gap-3 py-2.5 first:pt-0 last:pb-0">
              <div className="min-w-0 flex-1">
                <Link to={`/eleves?classe=${c.id}`} className="font-bold">{c.nom}</Link>
                <div className="text-[13px] text-muted-foreground">
                  {pl(c.effectif, "élève")}, présence {pourcent(c.assiduite)}{data.finances ? `, frais payés ${pourcent(c.recouvrement)}` : ""}
                </div>
              </div>
              <div className="flex shrink-0 flex-col items-end gap-1">
                {alertes.map(([m, e]) => <Pastille key={m} ton={e === "faible" ? "rouge" : "or"}>{ALERTES[m][e === "faible" ? 0 : 1]}</Pastille>)}
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[520px] border-separate border-spacing-0 [&_tbody_tr:last-child>*]:border-b-0">
            <thead>
              <tr className="text-[13px] text-muted-foreground [&>th]:border-b [&>th]:border-border [&>th]:px-3 [&>th]:py-2.5 [&>th]:font-medium">
                <th scope="col" className="w-[24%] text-left">Classe</th>
                <th scope="col" className="w-[13%] text-right">Effectif</th>
                <th scope="col" className="w-[15%] text-right">Présence</th>
                {data.finances ? <th scope="col" className="w-[16%] text-right">Frais payés</th> : null}
                <th scope="col" className="text-left">Ce qui alerte</th>
              </tr>
            </thead>
            <tbody>
              {classes.map(({ c, alertes }) => (
                <tr key={c.id}>
                  <th scope="row" className={cn(cellule, "whitespace-nowrap text-left font-bold")}><Link to={`/eleves?classe=${c.id}`} className="hover:underline">{c.nom}</Link></th>
                  <td className={cn(cellule, "text-right")}>{c.effectif}</td>
                  <td className={cn(cellule, "whitespace-nowrap text-right")}>{pourcent(c.assiduite)}</td>
                  {data.finances ? <td className={cn(cellule, "whitespace-nowrap text-right")}>{pourcent(c.recouvrement)}</td> : null}
                  <td className={cellule}>
                    <div className="flex flex-wrap gap-1.5">
                      {alertes.map(([m, e]) => <Pastille key={m} ton={e === "faible" ? "rouge" : "or"}>{ALERTES[m][e === "faible" ? 0 : 1]}</Pastille>)}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Carte>
  );
}

// ---------------------------------------------------------------------------------------------
// Vie scolaire : appels par classe, absences à justifier, portail
// ---------------------------------------------------------------------------------------------
export function AppelsParClasse({ p }: { p: Presence }) {
  if (!p.par_classe.length) return <Carte><p className="text-muted-foreground">Aucune classe ne vous est affectée pour l'appel.</p></Carte>;
  // Les classes dont l'appel reste à faire d'abord : c'est le travail du moment.
  const classes = [...p.par_classe].sort((x, y) => Number(x.fait) - Number(y.fait));
  return (
    <section aria-label="Appel par classe" className="grid grid-cols-[repeat(auto-fill,minmax(148px,1fr))] gap-2.5">
      {classes.map((c) => (
        <Link key={c.id} to={`/appel?classe=${c.id}`}
          className={cn("flex min-h-[72px] flex-col justify-center gap-0.5 rounded-xl px-3.5 py-2.5",
            !c.fait ? "border border-dashed border-danger/50 bg-danger-soft text-danger"
              : c.absents ? "bg-alerte-soft text-alerte" : "border border-border bg-card")}>
          <span className="font-bold">{c.nom}</span>
          <span className="text-[13px]">
            {!c.fait ? "Appel à faire" : c.absents || c.retards
              ? [c.absents ? pl(c.absents, "absent") : "", c.retards ? pl(c.retards, "retard") : ""].filter(Boolean).join(", ")
              : `${pl(c.effectif, "présent")}`}
          </span>
        </Link>
      ))}
    </section>
  );
}

export function SansJustificatif({ bloc }: { bloc: { total: number; absences: AbsenceAJustifier[] } }) {
  const rafraichir = useRafraichir();
  const [aJustifier, setAJustifier] = useState<AbsenceAJustifier | null>(null);
  const [motif, setMotif] = useState("");
  const [envoi, setEnvoi] = useState(false);
  async function justifier(e: FormEvent) {
    e.preventDefault();
    if (!aJustifier) return;
    setEnvoi(true);
    try {
      await patch(`/api/absences/${aJustifier.id}`, { justifiee: true, motif });
      toast.success("Absence justifiée");
      rafraichir("tableau-de-bord", "absences");
      setAJustifier(null);
      setMotif("");
    } catch (err) {
      toast.error(messageErreur(err));
    } finally {
      setEnvoi(false);
    }
  }
  return (
    <Carte titre="Absences sans justificatif" note="Sur les sept derniers jours, dans vos classes."
      action={<Link to="/appel" className={LIEN}>Toutes les absences</Link>}>
      {bloc.absences.length ? (
        <div className="divide-y divide-border">
          {bloc.absences.map((x) => {
            const d = depuis(x.date);
            return (
              <div key={x.id} className="flex items-center gap-2.5 py-2.5 first:pt-0 last:pb-0 md:gap-3">
                <div className="min-w-0 flex-1">
                  <Link to={`/eleves/${x.eleve_id}`} className="block truncate font-bold hover:underline">{x.eleve}</Link>
                  <div className="truncate text-[13px] text-muted-foreground">{x.classe}, {x.creneau.toLowerCase()}</div>
                </div>
                <span className="shrink-0">{d === "Aujourd'hui" ? <span className="text-sm">Aujourd'hui</span> : <Pastille ton={d === "Hier" ? "or" : "rouge"}>{d}</Pastille>}</span>
                <Button variant="secondary" className="shrink-0 px-3.5" onClick={() => setAJustifier(x)}>Justifier</Button>
              </div>
            );
          })}
          {bloc.total > bloc.absences.length ? <p className="pt-2.5 text-sm text-muted-foreground">Et {pl(bloc.total - bloc.absences.length, "autre absence", "autres absences")}.</p> : null}
        </div>
      ) : <p className="text-muted-foreground">Aucune absence à justifier cette semaine.</p>}

      <Dialog open={aJustifier !== null} onOpenChange={(o) => { if (!o) setAJustifier(null); }}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Justifier l'absence</DialogTitle>
            <DialogDescription>{aJustifier ? `${aJustifier.eleve}, ${aJustifier.classe}, le ${jourMois(aJustifier.date)} (${aJustifier.creneau.toLowerCase()}).` : ""}</DialogDescription>
          </DialogHeader>
          <form onSubmit={justifier} className="space-y-4">
            <Champ label="Motif" aide="Facultatif : certificat médical, mot des parents, convocation…">
              <Input id="motif-absence" autoFocus maxLength={120} value={motif} onChange={(e) => setMotif(e.target.value)} />
            </Champ>
            <DialogFooter>
              <Button type="button" variant="secondary" onClick={() => setAJustifier(null)}>Retour</Button>
              <Button type="submit" disabled={envoi}>Justifier l'absence</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </Carte>
  );
}

export function AuPortail({ p }: { p: PortailT }) {
  return (
    <Carte titre="Au portail aujourd'hui" action={<Button asChild><Link to="/controle">Contrôler les cartes</Link></Button>}>
      <p>
        <span className="font-heading text-[30px] font-bold leading-none">{p.passages}</span>{" "}
        <span className="text-muted-foreground">{p.passages > 1 ? "passages" : "passage"}{p.refuses ? `, dont ${pl(p.refuses, "refusé")}` : ""}</span>
      </p>
      {p.derniers.length ? (
        <div className="divide-y divide-border">
          {p.derniers.map((x, i) => (
            <div key={i} className="flex items-center gap-3 py-2 last:pb-0">
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium">{x.eleve}</div>
                <div className="text-[13px] text-muted-foreground">{x.lieu}, {dateHeure(x.le)}</div>
              </div>
              <Pastille ton={x.autorise ? "vert" : "rouge"}>{x.autorise ? "Entrée" : "Refusé"}</Pastille>
            </div>
          ))}
        </div>
      ) : <p className="text-muted-foreground">Aucune carte présentée pour l'instant.</p>}
    </Carte>
  );
}

// ---------------------------------------------------------------------------------------------
// Économat : guichet, ma caisse, derniers reçus
// ---------------------------------------------------------------------------------------------
export function Guichet() {
  const [q, setQ] = useState("");
  const [inscription, setInscription] = useState<number | null>(null);
  const { data: resultats } = useQuery({
    queryKey: ["inscriptions", "recherche", q],
    enabled: q.trim().length >= 2,
    queryFn: async () => (await api<Page<Inscription>>(`/api/inscriptions?statut=active&q=${encodeURIComponent(q.trim())}`)).results,
  });
  return (
    <Carte titre="Qui paie ?" note="Nom, prénom ou matricule de l'élève. Le reçu s'imprime à la fin.">
      <div className="relative">
        <Search aria-hidden className="pointer-events-none absolute left-3.5 top-1/2 size-5 -translate-y-1/2 text-muted-foreground" />
        <Input id="guichet-recherche" type="search" aria-label="Chercher l'élève qui paie" value={q} onChange={(e) => setQ(e.target.value)}
          placeholder="ex. Aminata Ndiaye ou A-102" className="h-12 pl-11 text-base" />
      </div>
      {q.trim().length < 2 ? null : !resultats ? <p className="text-sm text-muted-foreground">Recherche…</p> : resultats.length ? (
        <div className="divide-y divide-border">
          {resultats.slice(0, 8).map((i) => {
            // Le serveur renvoie « Prénom Nom (matricule) » : on sépare le nom du matricule.
            const [, nom = i.eleve_nom, matricule = ""] = /^(.*?)\s*\(([^)]*)\)$/.exec(i.eleve_nom) ?? [];
            const mots = nom.split(" ");
            return (
              <div key={i.id} className="flex items-center gap-3 py-2.5 last:pb-0">
                <Avatar prenom={mots[0]} nom={mots[mots.length - 1]} taille="sm" />
                <div className="min-w-0 flex-1">
                  <div className="truncate font-bold">{nom}</div>
                  <div className="truncate text-[13px] text-muted-foreground">{i.classe_nom}{matricule ? `, matricule ${matricule}` : ""}</div>
                </div>
                <Button className="shrink-0" onClick={() => setInscription(i.id)}>Encaisser</Button>
              </div>
            );
          })}
          {resultats.length > 8 ? <p className="pt-2.5 text-sm text-muted-foreground">Et {pl(resultats.length - 8, "autre élève", "autres élèves")} : précisez le nom ou tapez le matricule.</p> : null}
        </div>
      ) : <p className="text-sm text-muted-foreground">Aucun élève inscrit ne correspond.</p>}
      <Encaissement inscription={inscription} ouvert={inscription !== null} fermer={() => setInscription(null)} />
    </Carte>
  );
}

export function MaCaisse({ c }: { c: MaCaisseT }) {
  return (
    <Carte titre="Ma caisse" action={<Button asChild variant="secondary"><Link to="/caisse">Clôturer ma caisse</Link></Button>}>
      <div>
        <div className="whitespace-nowrap font-heading text-[30px] font-bold leading-tight">{fcfa(c.total)}</div>
        <div className="text-muted-foreground">{c.nombre ? `${pl(c.nombre, "reçu")} aujourd'hui.` : "Aucun reçu aujourd'hui."}</div>
      </div>
      {c.par_moyen.length ? (
        <dl className="divide-y divide-border">
          {c.par_moyen.map((m) => (
            <div key={m.moyen} className="flex items-baseline justify-between gap-3 py-2 last:pb-0">
              <dt>{m.libelle} <span className="text-[13px] text-muted-foreground">({m.nombre})</span></dt>
              <dd className="whitespace-nowrap font-bold">{fcfa(m.total)}</dd>
            </div>
          ))}
        </dl>
      ) : null}
    </Carte>
  );
}

export function DerniersRecus({ titre, paiements, vers }: { titre: string; paiements: PaiementRecent[]; vers: string }) {
  return (
    <Carte titre={titre} action={<Link to={vers} className={LIEN}>Tout voir</Link>}>
      {paiements.length ? (
        <div className="divide-y divide-border">
          {paiements.map((x) => (
            <button key={x.id} type="button" onClick={() => ouvrirDocument(`/recus/${x.id}`)}
              className="flex w-full items-center gap-3 py-2.5 text-left first:pt-0 last:pb-0 hover:text-accent-foreground">
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium">{x.eleve}</div>
                <div className="text-[13px] text-muted-foreground">{x.numero_recu}, {dateHeure(x.encaisse_le)}, {x.moyen.toLowerCase()}</div>
              </div>
              <span className="whitespace-nowrap font-bold">{fcfa(x.montant)}</span>
            </button>
          ))}
        </div>
      ) : <p className="text-muted-foreground">Aucun encaissement pour l'instant.</p>}
    </Carte>
  );
}

// ---------------------------------------------------------------------------------------------
// Enseignant : ma journée, notes à saisir
// ---------------------------------------------------------------------------------------------
export function MaJournee({ j }: { j: MaJourneeT }) {
  return (
    <Carte titre="Ma journée" note={j.cours.length ? undefined : "Aucun cours à l'emploi du temps aujourd'hui."}>
      {j.cours.length ? (
        <div className="divide-y divide-border">
          {j.cours.map((c) => (
            <div key={`${c.cours}-${c.debut}`} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3 first:pt-0 last:pb-0">
              <div className="w-[5.5rem] shrink-0 whitespace-nowrap font-heading text-lg font-bold leading-tight">
                {heure(c.debut)}<div className="font-sans text-[13px] font-normal text-muted-foreground">à {heure(c.fin)}</div>
              </div>
              <div className="min-w-[10rem] flex-1">
                <div className="font-bold">{c.matiere}, {c.classe}</div>
                <div className="mt-1 flex flex-wrap gap-1.5">
                  {c.salle ? <Pastille ton="gris">{c.salle}</Pastille> : null}
                  <Pastille ton={c.appel_fait ? "vert" : "or"}>{c.appel_fait ? "Appel fait" : "Appel à faire"}</Pastille>
                  <Pastille ton={c.cahier_fait ? "vert" : "or"}>{c.cahier_fait ? "Cahier signé" : "Cahier à signer"}</Pastille>
                </div>
              </div>
              <div className="flex flex-wrap gap-2">
                <Button asChild variant={c.appel_fait ? "secondary" : "default"}><Link to={`/appel?classe=${c.classe_id}`}>{c.appel_fait ? "Revoir l'appel" : "Faire l'appel"}</Link></Button>
                <Button asChild variant={c.appel_fait && !c.cahier_fait ? "default" : "secondary"}><Link to={`/cahier-de-textes?cours=${c.cours}${c.cahier_fait ? "" : "&nouvelle=1"}`}>{c.cahier_fait ? "Cahier" : "Signer la séance"}</Link></Button>
                <Button asChild variant="secondary"><Link to={`/notes?cours=${c.cours}`}>Notes</Link></Button>
              </div>
            </div>
          ))}
        </div>
      ) : null}
    </Carte>
  );
}

export function NotesASaisir({ j }: { j: MaJourneeT }) {
  return (
    <Carte titre="Notes à saisir" action={<Link to="/notes" className={LIEN}>Carnet de notes</Link>}>
      {j.a_noter.length ? (
        <div className="divide-y divide-border">
          {j.a_noter.map((e) => (
            <div key={e.id} className="flex flex-wrap items-center gap-x-3 gap-y-1.5 py-2.5 first:pt-0 last:pb-0">
              <div className="min-w-[9rem] flex-1">
                <div className="font-bold">{e.titre}</div>
                <div className="text-[13px] text-muted-foreground">{e.matiere}, {e.classe}, le {jourMois(e.date)}</div>
              </div>
              <Pastille ton={e.notes ? "or" : "rouge"}>{e.notes} sur {e.effectif}</Pastille>
              <Button asChild variant="secondary"><Link to={`/notes?cours=${e.cours}&evaluation=${e.id}`}>Saisir</Link></Button>
            </div>
          ))}
        </div>
      ) : <p className="text-muted-foreground">Toutes vos évaluations sont notées.</p>}
    </Carte>
  );
}

// ---------------------------------------------------------------------------------------------
// Raccourcis vers les rubriques de la personne
// ---------------------------------------------------------------------------------------------
export function Raccourcis({ liens }: { liens: { vers: string; libelle: string; detail: string }[] }) {
  if (!liens.length) return null;
  return (
    <section aria-label="Vos rubriques" className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
      {liens.map((l) => (
        <Link key={l.vers} to={l.vers} className="flex min-h-[64px] flex-col justify-center rounded-xl border border-border bg-card px-4 py-2.5 hover:border-input">
          <span className="font-bold">{l.libelle}</span>
          <span className="text-[13px] text-muted-foreground">{l.detail}</span>
        </Link>
      ))}
    </section>
  );
}
