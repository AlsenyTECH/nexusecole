// Les zones du guichet qui ne font qu'afficher : qui paie, le compte de l'élève, ma caisse, la clôture.
// L'état (élève choisi, échéances cochées, montant) vit dans Guichet.tsx, qui le passe ici en propriétés.
import { useState, type FormEvent, type ReactNode, type Ref } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { LockKeyhole, QrCode, Search, X } from "lucide-react";
import { toast } from "sonner";
import { Avatar, Champ } from "@/components/design";
import { Scanner } from "@/components/Scanner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { api, messageErreur, post, type Page } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { date, dateHeure, fcfa, pays } from "@/lib/format";
import { useRafraichir } from "@/lib/requetes";
import type { Echeance, Inscription, Situation } from "@/lib/types";
import { cn } from "@/lib/utils";
import type { MaCaisse as MaCaisseT } from "@/pages/accueil/types";

// ---------------------------------------------------------------------------------------------
// Données et petits outils
// ---------------------------------------------------------------------------------------------
export type LigneFile = { inscription: number; eleve: string; matricule: string; classe: string; du: number; date: string };
export type FileAttente = { periode: "semaine" | "retards"; eleves: number; montant: number; lignes: LigneFile[] };
/** Réponse de /api/finances/guichet. `file` est absent pour qui n'a pas le droit de voir les impayés. */
export type DonneesGuichet = { ma_caisse: MaCaisseT; file: FileAttente | null; recu_aux_familles: boolean };

const pl = (n: number, mot: string, pluriel = `${mot}s`) => `${n} ${n > 1 ? pluriel : mot}`;
const CARTE = "flex min-w-0 flex-col rounded-xl border border-border bg-card";
const LIEN = "font-medium text-accent-foreground underline underline-offset-2 hover:no-underline";

/** « 150 000 FCFA » : le nombre en grand, la monnaie en petit, jamais coupés au milieu du nombre. */
export function Somme({ n }: { n: number }) {
  const texte = fcfa(n);
  const unite = `\u00a0${pays.devise}`;
  if (!texte.endsWith(unite)) return <span className="whitespace-nowrap">{texte}</span>;
  return <><span className="whitespace-nowrap">{texte.slice(0, -unite.length)}</span> <span className="text-[0.55em] font-semibold">{pays.devise}</span></>;
}

/** « 771234567 » ou « 77 123 45 67 » → 77 123 45 67, en espaces insécables : un numéro ne se coupe pas en fin de ligne. */
function telephone(t: string) {
  const chiffres = t.replace(/\s/g, "");
  const lisible = /^\d{9}$/.test(chiffres) ? chiffres.replace(/^(\d{2})(\d{3})(\d{2})(\d{2})$/, "$1 $2 $3 $4") : t.trim();
  return lisible.replace(/ /g, "\u00a0");
}

type Etat = { ton: "ok" | "alerte" | "calme"; court: string; long: string };
/** Où en est une échéance par rapport à aujourd'hui (`jour` au format AAAA-MM-JJ). */
export function etatEcheance(e: Echeance, jour: string): Etat {
  if (e.reste <= 0) return { ton: "ok", court: "Soldée", long: "Soldée" };
  const jours = Math.round((Date.parse(jour) - Date.parse(e.date_limite)) / 86_400_000);
  if (jours > 0) return { ton: "alerte", court: `Échue, ${pl(jours, "jour")}`, long: `Échue depuis ${pl(jours, "jour")}` };
  if (jours === 0) return { ton: "alerte", court: "Aujourd'hui", long: "À régler aujourd'hui" };
  return { ton: "calme", court: "À venir", long: `À venir, ${date(e.date_limite, { day: "numeric", month: "long", year: "numeric" })}` };
}

// ---------------------------------------------------------------------------------------------
// Zone 1 : qui paie ? Recherche, carte de l'élève, puis les élèves attendus
// ---------------------------------------------------------------------------------------------
function LigneEleve({ nom, detail, du, urgent, actif, onClick }: {
  nom: string; detail: string; du?: number; urgent?: boolean; actif?: boolean; onClick: () => void;
}) {
  return (
    <button type="button" onClick={onClick} aria-pressed={actif}
      className={cn("flex min-h-14 w-full flex-col justify-center rounded-xl px-2.5 py-1.5 text-left transition-colors",
        actif ? "bg-primary-soft" : "hover:bg-muted")}>
      <span className="block w-full truncate font-bold">{nom}</span>
      <span className="flex w-full items-baseline justify-between gap-2 text-[13px]">
        <span className="min-w-0 truncate text-muted-foreground">{detail}</span>
        {du ? <span className={cn("shrink-0 whitespace-nowrap font-bold", urgent ? "text-danger" : "text-alerte")}>{fcfa(du)}</span> : null}
      </span>
    </button>
  );
}

export function QuiPaie({ q, setQ, champ, file, choisi, choisir, carte }: {
  q: string; setQ: (q: string) => void; champ: Ref<HTMLInputElement>; file: FileAttente | null | undefined;
  choisi: number | null; choisir: (inscription: number) => void; carte: boolean;
}) {
  const [scan, setScan] = useState(false);
  const terme = q.trim();
  const { data: resultats, error } = useQuery({
    queryKey: ["inscriptions", "recherche", terme],
    enabled: terme.length >= 2,
    queryFn: async () => (await api<Page<Inscription>>(`/api/inscriptions?statut=active&q=${encodeURIComponent(terme)}`)).results,
  });

  // La carte de l'élève (QR code ou numéro imprimé) ouvre directement son compte.
  async function lire(qr: string) {
    try {
      const c = await post<{ eleve: { prenom: string; nom: string }; inscription: number | null }>("/api/cartes/lire", { qr });
      if (!c.inscription) {
        toast.error(`${c.eleve.prenom} ${c.eleve.nom} n'est pas inscrit cette année.`);
        return;
      }
      setScan(false);
      choisir(c.inscription);
    } catch (e) {
      toast.error(messageErreur(e));
    }
  }

  return (
    <section aria-label="Qui paie ?" className={cn(CARTE, "gap-3 p-4")}>
      <label htmlFor="guichet-recherche" className="font-bold">Qui paie ?</label>
      {/* Entrée ouvre le premier résultat : le caissier ne quitte pas le clavier. */}
      <form role="search" className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (resultats?.[0]) choisir(resultats[0].id); }}>
        <div className="relative min-w-0 flex-1">
          <Search aria-hidden className="pointer-events-none absolute left-3 top-1/2 size-5 -translate-y-1/2 text-muted-foreground" />
          <Input ref={champ} id="guichet-recherche" type="search" autoComplete="off" value={q} onChange={(e) => setQ(e.target.value)}
            placeholder="Nom ou matricule" className="h-12 border-2 border-primary pl-10 text-base sm:text-base" />
        </div>
        {carte ? (
          <Button type="button" variant="secondary" className="size-12 shrink-0 px-0 [&_svg]:size-5" aria-label="Scanner la carte de l'élève" onClick={() => setScan(true)}>
            <QrCode />
          </Button>
        ) : null}
      </form>

      {terme.length >= 2 ? (
        error ? <p className="text-sm text-danger">{messageErreur(error)}</p>
          : !resultats ? <p className="text-sm text-muted-foreground">Recherche…</p>
          : resultats.length ? (
            <div className="flex flex-col gap-1">
              {resultats.slice(0, 8).map((i) => {
                // Le serveur renvoie « Prénom Nom (matricule) » : on sépare le nom du matricule.
                const [, nom = i.eleve_nom, matricule = ""] = /^(.*?)\s*\(([^)]*)\)$/.exec(i.eleve_nom) ?? [];
                return <LigneEleve key={i.id} nom={nom} detail={`${i.classe_nom}${matricule ? `, matricule ${matricule}` : ""}`}
                  actif={i.id === choisi} onClick={() => choisir(i.id)} />;
              })}
              {resultats.length > 8 ? <p className="px-2.5 text-sm text-muted-foreground">Et {pl(resultats.length - 8, "autre élève", "autres élèves")} : précisez le nom ou tapez le matricule.</p> : null}
            </div>
          ) : <p className="text-sm text-muted-foreground">Aucun élève inscrit ne correspond.</p>
      ) : file ? (
        // Sur un écran étroit, la liste d'attente laisse la place au compte dès qu'un élève est choisi.
        <div className={cn("flex-col gap-2", choisi ? "hidden @min-[1000px]:flex" : "flex")}>
          {file.eleves ? (
            <>
              <p className="text-[13px] text-muted-foreground">
                {file.periode === "semaine" ? "Échéances de la semaine" : "Retards les plus récents"}, {pl(file.eleves, "élève")}
              </p>
              <div className="flex flex-col gap-1">
                {file.lignes.map((l) => (
                  <LigneEleve key={l.inscription} nom={l.eleve} du={l.du} urgent={file.periode === "retards"} actif={l.inscription === choisi}
                    detail={`${l.classe}, dû le ${date(l.date, { day: "numeric", month: "short" })}`}
                    onClick={() => choisir(l.inscription)} />
                ))}
              </div>
              {file.eleves > file.lignes.length ? <Link to="/impayes" className={cn(LIEN, "px-2.5 text-sm")}>Voir les {file.eleves} élèves</Link> : null}
            </>
          ) : <p className="text-sm text-muted-foreground">Aucune échéance cette semaine, aucun retard.</p>}
        </div>
      ) : (
        <p className={cn("text-sm text-muted-foreground", choisi && "hidden @min-[1000px]:block")}>
          Tapez au moins deux lettres du nom, ou le matricule.{carte ? " Vous pouvez aussi scanner la carte de l'élève." : ""}
        </p>
      )}

      <Dialog open={scan} onOpenChange={setScan}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Scanner la carte de l'élève</DialogTitle>
            <DialogDescription>Présentez la carte devant la caméra, ou tapez le numéro imprimé sous le QR code. Le compte de l'élève s'ouvre aussitôt.</DialogDescription>
          </DialogHeader>
          {scan ? <Scanner onLecture={lire} /> : null}
        </DialogContent>
      </Dialog>
    </section>
  );
}

// ---------------------------------------------------------------------------------------------
// Zone 2 : le compte de l'élève, ses échéances à cocher
// ---------------------------------------------------------------------------------------------
// Sur une zone large (560 px et plus), les lignes s'alignent en colonnes comme un tableau ;
// plus étroit, chaque échéance tient sur deux lignes (nom, puis état).
const COLONNES = "@min-[560px]:grid @min-[560px]:grid-cols-[22px_minmax(0,1fr)_84px_104px_108px] @min-[560px]:gap-x-3";
const TONS = { ok: "font-bold text-ok", alerte: "font-bold text-alerte", calme: "text-muted-foreground" };

function Mesure({ libelle, n, ton }: { libelle: string; n: number; ton?: "danger" | "ok" }) {
  return (
    <div className="flex min-w-0 items-baseline justify-between gap-3 bg-card px-3.5 py-2 @min-[400px]:block @min-[400px]:py-2.5">
      <dt className="text-[13px] text-muted-foreground">{libelle}</dt>
      <dd className={cn("font-heading text-[19px] font-bold leading-tight @min-[480px]:text-[22px]", ton === "danger" && "text-danger", ton === "ok" && "text-ok")}>
        <Somme n={n} />
      </dd>
    </div>
  );
}

export function CompteEleve({ s, attente, erreur, jour, choisies, basculer, fermer, ancre }: {
  s: Situation | undefined; attente: boolean; erreur: unknown; jour: string;
  choisies: number[]; basculer: (id: number) => void; fermer: () => void; ancre: Ref<HTMLElement>;
}) {
  const { peut } = useAuth();
  const [toutes, setToutes] = useState(false); // montrer aussi les échéances lointaines
  let contenu: ReactNode;
  if (erreur) {
    contenu = (
      <>
        <h2 className="text-lg font-bold">Ce compte ne s'ouvre pas</h2>
        <p className="text-muted-foreground">{messageErreur(erreur)}</p>
        <Button variant="secondary" className="self-start" onClick={fermer}>Choisir un autre élève</Button>
      </>
    );
  } else if (attente || !s) {
    contenu = attente ? (
      <div aria-busy className="space-y-3">
        <span className="block h-7 w-1/2 animate-pulse rounded bg-muted" />
        <span className="block h-4 w-3/4 animate-pulse rounded bg-muted/70" />
        <span className="block h-24 animate-pulse rounded-xl bg-muted/70" />
      </div>
    ) : (
      <>
        <h2 className="text-lg font-bold md:text-xl">Compte de l'élève</h2>
        <p className="max-w-[52ch] text-muted-foreground">
          Cherchez l'élève qui paie ou choisissez-le dans la liste. Son compte s'ouvre ici, avec ses échéances à cocher.
        </p>
      </>
    );
  } else {
    const mots = s.nom.split(" ");
    const ouvertes = s.echeances.filter((e) => e.reste > 0);
    const soldees = s.echeances.filter((e) => e.reste <= 0);
    // On montre d'abord ce qui presse : les échéances échues, les deux prochaines et celles déjà cochées.
    const proches = ouvertes.filter((e) => e.date_limite <= jour).length + 2;
    const visibles = toutes ? ouvertes : ouvertes.filter((e, i) => i < proches || choisies.includes(e.id));
    const cachees = ouvertes.length - visibles.length;
    contenu = (
      <>
        <div className="flex items-start gap-3.5">
          <Avatar prenom={mots[0]} nom={mots[mots.length - 1]} className="size-[52px] text-base" />
          <div className="min-w-0 flex-1">
            <h2 className="text-[22px] font-bold leading-tight md:text-2xl">{s.nom}</h2>
            <p className="text-muted-foreground">
              {s.classe}, matricule {s.matricule}.
              {s.responsable ? ` Responsable\u00a0: ${s.responsable.nom ? `${s.responsable.nom}, ` : ""}${telephone(s.responsable.telephone)}` : ""}
            </p>
            {peut("eleves.voir") ? <Link to={`/eleves/${s.eleve_id}`} className={cn(LIEN, "mt-1 inline-block")}>Ouvrir le dossier</Link> : null}
          </div>
          <Button variant="ghost" size="icon" className="-mr-2 -mt-2 shrink-0" aria-label="Fermer ce compte" onClick={fermer}><X /></Button>
        </div>

        <dl className="grid gap-px overflow-hidden rounded-xl border border-border bg-border @min-[400px]:grid-cols-3">
          <Mesure libelle="Reste dû" n={s.reste} />
          <Mesure libelle="En retard" n={s.en_retard} ton={s.en_retard ? "danger" : undefined} />
          <Mesure libelle="Déjà payé" n={s.paye} ton="ok" />
        </dl>

        {ouvertes.length ? (
          <div role="group" aria-label="Échéances à régler" className="-mx-1.5 flex flex-col gap-1">
            <div aria-hidden className={cn("hidden px-3 text-[13px] text-muted-foreground", COLONNES)}>
              <span /><span>Échéance</span><span>Date limite</span><span className="text-right">Montant</span><span>État</span>
            </div>
            {visibles.map((e) => {
              const etat = etatEcheance(e, jour);
              const coche = choisies.includes(e.id);
              return (
                <label key={e.id} className={cn("flex cursor-pointer items-center gap-3 rounded-xl px-3 py-2.5 transition-colors", COLONNES,
                  etat.ton === "alerte" ? "bg-alerte-soft" : coche ? "bg-primary-soft" : "hover:bg-muted")}>
                  <Checkbox className="size-[22px]" checked={coche} onCheckedChange={() => basculer(e.id)} />
                  <span className="min-w-0 flex-1">
                    <span className={cn("block", coche ? "font-bold" : "font-medium")}>{e.libelle}</span>
                    <span className={cn("block text-[13px] @min-[560px]:hidden", etat.ton === "alerte" ? "text-alerte" : "text-muted-foreground")}>{etat.long}</span>
                    {e.paye > 0 ? <span className="block text-[13px] text-muted-foreground">Déjà versé : {fcfa(e.paye)}</span> : null}
                  </span>
                  <span className="hidden whitespace-nowrap @min-[560px]:block">{date(e.date_limite, { day: "2-digit", month: "2-digit", year: "numeric" })}</span>
                  <span className={cn("shrink-0 whitespace-nowrap text-right", coche && "font-bold")}>{fcfa(e.reste)}</span>
                  <span className={cn("hidden text-[13px] @min-[560px]:block", TONS[etat.ton])}>{etat.court}</span>
                </label>
              );
            })}
            {cachees > 0 || toutes ? (
              <button type="button" onClick={() => setToutes(!toutes)} className={cn(LIEN, "self-start px-3 py-1.5 text-sm")}>
                {toutes ? "Ne montrer que les prochaines échéances" : `Montrer les ${pl(cachees, "échéance suivante", "échéances suivantes")}`}
              </button>
            ) : null}
          </div>
        ) : <p className="rounded-xl bg-ok-soft px-3.5 py-3 font-bold text-ok">Tout est réglé pour cet élève.</p>}

        {soldees.length ? (
          <details className="text-sm">
            <summary className="cursor-pointer text-muted-foreground hover:text-foreground">{pl(soldees.length, "échéance soldée", "échéances soldées")}</summary>
            <ul className="mt-2 divide-y divide-border">
              {soldees.map((e) => (
                <li key={e.id} className="flex items-baseline justify-between gap-3 py-1.5">
                  <span className="min-w-0 truncate">{e.libelle}</span>
                  <span className="whitespace-nowrap text-muted-foreground">{fcfa(e.montant)}</span>
                </li>
              ))}
            </ul>
          </details>
        ) : null}

        {ouvertes.length ? (
          <p className="text-sm text-muted-foreground">
            Cochez ce que la famille règle aujourd'hui. Un paiement en avance est accepté, un paiement partiel se saisit sur le reçu.
          </p>
        ) : null}
      </>
    );
  }
  return (
    // Écran étroit sans élève choisi : la zone vide n'apporte rien, on ne la montre pas.
    <section ref={ancre} aria-label="Compte de l'élève"
      className={cn(CARTE, "@container scroll-mt-20 gap-4 p-4 md:p-[22px]", !s && !attente && !erreur && "hidden @min-[640px]:flex")}>
      {contenu}
    </section>
  );
}

// ---------------------------------------------------------------------------------------------
// Ma caisse : ce que j'ai encaissé aujourd'hui, et la clôture
// ---------------------------------------------------------------------------------------------
export function MaCaisse({ c, cloturer }: { c: MaCaisseT | undefined; cloturer: () => void }) {
  if (!c) return null;
  const depuis = c.premier_recu ? new Date(c.premier_recu).toLocaleTimeString("fr-FR", { hour: "numeric", minute: "2-digit" }).replace(":", " h ") : null;
  return (
    <section aria-label="Ma caisse" className="flex min-w-0 flex-col gap-2 rounded-xl bg-muted px-4 py-4 md:px-[22px]">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <h2 className="font-bold">Ma caisse</h2>
        {c.total !== null ? <span className="whitespace-nowrap font-heading text-xl font-bold">{fcfa(c.total)}</span> : null}
      </div>
      {c.par_moyen.length ? (
        <dl className="flex flex-col gap-1">
          {c.par_moyen.map((m) => (
            <div key={m.moyen} className="flex items-baseline justify-between gap-3">
              <dt className="min-w-0">{m.libelle} <span className="text-[13px] text-muted-foreground">({m.nombre})</span></dt>
              <dd className="whitespace-nowrap font-bold">{m.total === null ? "à compter" : fcfa(m.total)}</dd>
            </div>
          ))}
        </dl>
      ) : null}
      <p className="text-sm text-muted-foreground">
        {c.nombre ? `${pl(c.nombre, "reçu")} aujourd'hui${depuis ? `, le premier à ${depuis}` : ""}.` : "Aucun reçu à votre nom aujourd'hui."}
        {c.derniere_cloture ? ` Dernière clôture : ${dateHeure(c.derniere_cloture)}.` : ""}
        {c.especes_masquees && c.nombre ? " Le total des espèces ne s'affiche pas : vous le comptez à la clôture." : ""}
      </p>
      <Button variant="secondary" className="mt-1" onClick={cloturer}><LockKeyhole /> Clôturer ma caisse</Button>
    </section>
  );
}

/** Clôture « à l'aveugle » : on compte les billets et les pièces sans voir le montant attendu. */
export function ClotureAveugle({ ouvert, fermer }: { ouvert: boolean; fermer: () => void }) {
  const rafraichir = useRafraichir();
  const [declare, setDeclare] = useState("");
  const [observation, setObservation] = useState("");
  const [envoi, setEnvoi] = useState(false);
  async function valider(e: FormEvent) {
    e.preventDefault();
    setEnvoi(true);
    try {
      const r = await post<{ ecart?: number }>("/api/finances/clotures", { declare: Number(declare.replace(/\D/g, "")), observation });
      toast.success(r.ecart === undefined ? "Clôture enregistrée. Remettez les espèces au responsable."
        : r.ecart === 0 ? "Clôture enregistrée : caisse juste." : `Clôture enregistrée : écart de ${fcfa(r.ecart)}.`);
      setDeclare(""); setObservation("");
      rafraichir("guichet", "tableau-de-bord");
      fermer();
    } catch (err) {
      toast.error(messageErreur(err));
    } finally {
      setEnvoi(false);
    }
  }
  return (
    <Dialog open={ouvert} onOpenChange={(o) => !o && fermer()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Clôturer ma caisse</DialogTitle>
          <DialogDescription>
            Comptez les espèces que vous avez en main (frais et recharges de porte-monnaie depuis votre dernière clôture)
            et indiquez le total. Le montant attendu ne s'affiche pas : c'est la règle d'une clôture honnête.
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={valider} className="space-y-4">
          <Champ label={`Espèces comptées (${pays.devise})`}><Input required inputMode="numeric" value={declare} onChange={(e) => setDeclare(e.target.value)} placeholder="ex. 245 000" /></Champ>
          <Champ label="Observation (facultatif)"><Input value={observation} onChange={(e) => setObservation(e.target.value)} placeholder="ex. billet de 10 000 douteux mis de côté" /></Champ>
          <DialogFooter>
            <Button type="button" variant="secondary" onClick={fermer}>Retour</Button>
            <Button type="submit" disabled={envoi || !declare.trim()}>Enregistrer la clôture</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
