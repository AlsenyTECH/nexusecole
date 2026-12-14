import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Banknote, Calculator, Check, FileText, MessageCircle, Printer, Settings2, TriangleAlert, Undo2, Users } from "lucide-react";
import { toast } from "sonner";
import { Champ, Choix, EnTete, Indicateur, Liste, Pastille, Section } from "@/components/design";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { api, messageErreur, patch, post, remplacer } from "@/lib/api";
import { aujourdhui, date, fcfa, MOYENS } from "@/lib/format";
import { lienWhatsApp, useRafraichir } from "@/lib/requetes";

type Bulletin = {
  id: number; employe: number; nom: string; fonction: string; contrat_libelle: string; a_l_heure: boolean; mois: string; heures: number;
  primes: number; retenue: number; note: string; brut: number; net: number; charges_patronales: number; statut: "brouillon" | "valide" | "paye";
  alertes: string[]; telephone: string; moyen_prefere: string; moyen: string; reference: string; paye_le: string | null;
};
type LigneB = { code: string; libelle: string; base: number; taux: number | null; gain: number; salarie: number; employeur: number };
type Detail = Bulletin & {
  lignes: LigneB[]; numero_social: string; parts: number; date_embauche: string | null; libelle_mois: string; numero_paiement: string;
  valide_par: string; ecole: { nom: string; ville: string; telephone: string };
};
type Reponse = {
  libelle: string; bulletins: Bulletin[]; brut: number; net: number; charges_patronales: number; cout_total: number; paye: number;
  a_reverser: { code: string; libelle: string; montant: number }[]; sans_fiche: number;
};
const STATUTS = { brouillon: ["À vérifier", "or"], valide: ["Validé", "bleu"], paye: ["Payé", "vert"] } as const;
const MOYENS_PAIE = [["wave", "Wave"], ["orange_money", "Orange Money"], ["virement", "Virement bancaire"], ["cheque", "Chèque"], ["especes", "Espèces"]];

/** Paie du mois : on prépare, on vérifie, on valide, on paie. Chaque versement s'inscrit dans les dépenses. */
export function Paie() {
  const rafraichir = useRafraichir();
  const [mois, setMois] = useState(aujourdhui().slice(0, 7));
  const [modif, setModif] = useState<Bulletin | null>(null);
  const [paiement, setPaiement] = useState<Bulletin | null>(null);
  const [reglages, setReglages] = useState(false);
  const [calcul, setCalcul] = useState(false);
  const { data } = useQuery({ queryKey: ["paie", mois], queryFn: () => api<Reponse>(`/api/paie?mois=${mois}`) });

  async function preparer() {
    setCalcul(true);
    try {
      const r = await post<{ bulletins: number }>("/api/paie", { mois });
      toast.success(`${r.bulletins} bulletin${r.bulletins > 1 ? "s" : ""} préparé${r.bulletins > 1 ? "s" : ""} : vérifiez-les avant de valider`);
      rafraichir("paie");
    } catch (e) { toast.error(messageErreur(e)); } finally { setCalcul(false); }
  }
  async function action(b: Bulletin, quoi: "valider" | "rouvrir") {
    try { await post(`/api/paie/bulletins/${b.id}/${quoi}`, {}); rafraichir("paie"); } catch (e) { toast.error(messageErreur(e)); }
  }
  async function toutValider() {
    const pretes = data?.bulletins.filter((b) => b.statut === "brouillon" && b.net > 0) ?? [];
    if (!pretes.length || !confirm(`Valider ${pretes.length} bulletin${pretes.length > 1 ? "s" : ""} ? Un bulletin validé ne se modifie plus.`)) return;
    for (const b of pretes) { try { await post(`/api/paie/bulletins/${b.id}/valider`, {}); } catch (e) { toast.error(`${b.nom} : ${messageErreur(e)}`); } }
    rafraichir("paie");
  }

  return (
    <div className="space-y-6">
      <EnTete titre="Paie" sousTitre="Salaires des permanents et vacations, avec les cotisations sociales et l'impôt retenus à la source."
        actions={<>
          <Input type="month" value={mois} max={aujourdhui().slice(0, 7)} onChange={(e) => setMois(e.target.value || aujourdhui().slice(0, 7))} className="h-9 w-auto" aria-label="Mois" />
          <Button variant="outline" size="icon" aria-label="Taux" onClick={() => setReglages(true)}><Settings2 /></Button>
          <Button onClick={preparer} disabled={calcul}><Calculator /> {data?.bulletins.length ? "Recalculer" : "Préparer la paie"}</Button>
        </>} />

      <div className="grid gap-4 sm:grid-cols-3">
        <Indicateur icone={Banknote} valeur={fcfa(data?.net ?? 0)} libelle="net à verser au personnel" detail={data ? `${fcfa(data.paye)} déjà payés` : undefined} ton="vert" />
        <Indicateur icone={FileText} valeur={fcfa((data?.cout_total ?? 0) - (data?.net ?? 0))} libelle="à reverser (IPRES, CSS, impôts)" ton="or" />
        <Indicateur icone={Users} valeur={fcfa(data?.cout_total ?? 0)} libelle="coût total du personnel" ton="bleu" />
      </div>
      {data?.sans_fiche ? (
        <Link to="/personnel-rh" className="flex items-center gap-2 rounded-xl border border-or/40 bg-or-soft px-4 py-3 text-sm text-[#5c4100]">
          <TriangleAlert className="size-4" /> {data.sans_fiche} personne{data.sans_fiche > 1 ? "s n'ont" : " n'a"} ni salaire ni taux horaire : complétez les fiches dans « Personnel et vacations ».
        </Link>
      ) : null}

      <Section titre={data ? `Bulletins de ${data.libelle}` : "Bulletins"}
        action={data?.bulletins.some((b) => b.statut === "brouillon" && b.net > 0) ? <Button size="sm" variant="outline" onClick={toutValider}><Check /> Tout valider</Button> : undefined}>
        {data?.bulletins.length ? (
          <Liste>
            {data.bulletins.map((b) => {
              const wa = b.statut !== "brouillon" ? lienWhatsApp(b.telephone, `Bonjour ${b.nom}, votre bulletin de ${data.libelle} : net à payer ${fcfa(b.net)}${b.statut === "paye" ? `, versé par ${MOYENS[b.moyen] ?? b.moyen}${b.reference ? ` (réf. ${b.reference})` : ""}` : ""}.`) : null;
              return (
                <div key={b.id} className="flex flex-wrap items-center gap-3 px-4 py-3 text-sm">
                  <div className="min-w-0 flex-1">
                    <div className="font-medium">{b.nom} <span className="text-xs font-normal text-muted-foreground">· {b.fonction || "—"} · {b.contrat_libelle}</span></div>
                    <div className="text-xs text-muted-foreground">
                      {b.a_l_heure ? `${b.heures} h · ` : ""}brut {fcfa(b.brut)}{b.primes ? ` · dont primes ${fcfa(b.primes)}` : ""}{b.retenue ? ` · avance ${fcfa(b.retenue)}` : ""}
                      {b.alertes.length ? <span className="text-destructive"> · {b.alertes.join(" · ")}</span> : null}
                    </div>
                  </div>
                  <Pastille ton={STATUTS[b.statut][1]}>{STATUTS[b.statut][0]}</Pastille>
                  <span className="chiffres w-28 text-right font-semibold">{fcfa(b.net)}</span>
                  <Button asChild size="sm" variant="ghost"><Link to={`/paie/bulletins/${b.id}`} target="_blank"><FileText /> Bulletin</Link></Button>
                  {b.statut === "brouillon" ? (
                    <><Button size="sm" variant="outline" onClick={() => setModif(b)}>Ajuster</Button><Button size="sm" onClick={() => action(b, "valider")}><Check /> Valider</Button></>
                  ) : null}
                  {b.statut === "valide" ? (
                    <><Button size="icon" variant="ghost" aria-label="Rouvrir" onClick={() => action(b, "rouvrir")}><Undo2 /></Button><Button size="sm" onClick={() => setPaiement(b)}><Banknote /> Payer</Button></>
                  ) : null}
                  {wa ? <Button asChild size="icon" variant="ghost" aria-label="Envoyer par WhatsApp"><a href={wa} target="_blank" rel="noreferrer"><MessageCircle /></a></Button> : null}
                </div>
              );
            })}
          </Liste>
        ) : data ? <EmptyState icon={Calculator} title="Paie non préparée" description="Cliquez sur « Préparer la paie » : les heures des vacataires viennent de l'emploi du temps et des absences notées." /> : null}
      </Section>

      {data?.a_reverser.length ? (
        <Section titre="À reverser aux organismes">
          <Liste>
            {data.a_reverser.map((a) => (
              <div key={a.code} className="flex items-center justify-between gap-3 px-4 py-2.5 text-sm"><span>{a.libelle}</span><span className="chiffres font-semibold">{fcfa(a.montant)}</span></div>
            ))}
          </Liste>
          <p className="mt-2 text-xs text-muted-foreground">Ces montants (parts du salarié et de l'employeur) sont dus à l'IPRES, à la CSS, à l'IPM et aux impôts. Enregistrez leur versement dans les Dépenses, catégorie « Charges sociales et impôts ». Faites vérifier les taux par votre comptable.</p>
        </Section>
      ) : null}

      {modif ? <Ajuster bulletin={modif} fermer={() => setModif(null)} /> : null}
      {paiement ? <Payer bulletin={paiement} fermer={() => setPaiement(null)} /> : null}
      {reglages ? <Taux fermer={() => setReglages(false)} /> : null}
    </div>
  );
}

function Ajuster({ bulletin, fermer }: { bulletin: Bulletin; fermer: () => void }) {
  const rafraichir = useRafraichir();
  const [f, setF] = useState({ heures: String(bulletin.heures), primes: String(bulletin.primes || ""), retenue: String(bulletin.retenue || ""), note: bulletin.note });
  async function enregistrer(e: FormEvent) {
    e.preventDefault();
    try { await patch(`/api/paie/bulletins/${bulletin.id}`, f); rafraichir("paie"); fermer(); } catch (err) { toast.error(messageErreur(err)); }
  }
  return (
    <Dialog open onOpenChange={(o) => !o && fermer()}>
      <DialogContent>
        <DialogHeader><DialogTitle>{bulletin.nom}</DialogTitle><DialogDescription>Ajustements du mois, avant validation.</DialogDescription></DialogHeader>
        <form onSubmit={enregistrer} className="grid gap-4">
          {bulletin.a_l_heure ? <Champ label="Heures à payer" aide="Proposées d'après l'emploi du temps, les absences et les remplacements"><Input inputMode="decimal" value={f.heures} onChange={(e) => setF({ ...f, heures: e.target.value.replace(",", ".") })} /></Champ> : null}
          <Champ label="Primes du mois (FCFA)"><Input inputMode="numeric" value={f.primes} onChange={(e) => setF({ ...f, primes: e.target.value.replace(/\D/g, "") })} /></Champ>
          <Champ label="Avance déjà versée ou retenue (FCFA)"><Input inputMode="numeric" value={f.retenue} onChange={(e) => setF({ ...f, retenue: e.target.value.replace(/\D/g, "") })} /></Champ>
          <Champ label="Note"><Input value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} /></Champ>
          <DialogFooter><Button type="button" variant="outline" onClick={fermer}>Annuler</Button><Button type="submit">Recalculer</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function Payer({ bulletin, fermer }: { bulletin: Bulletin; fermer: () => void }) {
  const rafraichir = useRafraichir();
  const [moyen, setMoyen] = useState(MOYENS_PAIE.some(([c]) => c === bulletin.moyen_prefere) ? bulletin.moyen_prefere : "wave");
  const [reference, setReference] = useState("");
  async function payer(e: FormEvent) {
    e.preventDefault();
    try {
      await post(`/api/paie/bulletins/${bulletin.id}/payer`, { moyen, reference });
      toast.success("Versement enregistré et inscrit dans les dépenses");
      rafraichir("paie", "depenses", "tresorerie-ecole");
      fermer();
    } catch (err) { toast.error(messageErreur(err)); }
  }
  return (
    <Dialog open onOpenChange={(o) => !o && fermer()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Payer {bulletin.nom}</DialogTitle>
          <DialogDescription>Faites le versement de {fcfa(bulletin.net)} depuis votre application Wave, Orange Money ou votre banque, puis notez-le ici.</DialogDescription>
        </DialogHeader>
        <form onSubmit={payer} className="grid gap-4">
          <Champ label="Versé par"><Choix value={moyen} onChange={(e) => setMoyen(e.target.value)}>{MOYENS_PAIE.map(([c, l]) => <option key={c} value={c}>{l}</option>)}</Choix></Champ>
          <Champ label="Référence du versement" aide={moyen === "especes" ? "Facultative pour les espèces" : "Numéro de transaction, de virement ou de chèque"}>
            <Input required={moyen !== "especes"} value={reference} onChange={(e) => setReference(e.target.value)} />
          </Champ>
          <DialogFooter><Button type="button" variant="outline" onClick={fermer}>Annuler</Button><Button type="submit"><Banknote /> Enregistrer le versement</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function Taux({ fermer }: { fermer: () => void }) {
  const rafraichir = useRafraichir();
  type T = { cle: string; libelle: string; valeur: number; defaut: number };
  const { data } = useQuery({ queryKey: ["paie-reglages"], queryFn: () => api<{ taux: T[] }>("/api/paie/reglages") });
  const [f, setF] = useState<Record<string, string>>({});
  async function enregistrer(e: FormEvent) {
    e.preventDefault();
    try {
      await remplacer("/api/paie/reglages", { taux: Object.fromEntries(Object.entries(f).map(([c, v]) => [c, Number(v.replace(",", ".")) || 0])) });
      toast.success("Taux enregistrés : recalculez la paie pour les appliquer");
      rafraichir("paie-reglages");
      fermer();
    } catch (err) { toast.error(messageErreur(err)); }
  }
  return (
    <Dialog open onOpenChange={(o) => !o && fermer()}>
      <DialogContent className="max-h-[90dvh] max-w-xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Taux de la paie</DialogTitle>
          <DialogDescription>Valeurs en usage au Sénégal, à faire confirmer par votre comptable. L'accident du travail et l'IPM dépendent de votre établissement.</DialogDescription>
        </DialogHeader>
        <form onSubmit={enregistrer} className="grid gap-3">
          {data?.taux.map((t) => (
            <label key={t.cle} className="grid grid-cols-[1fr_7rem] items-center gap-3 text-sm">
              <span>{t.libelle}{t.valeur !== t.defaut ? <span className="text-xs text-muted-foreground"> · usuel : {t.defaut}</span> : null}</span>
              <Input inputMode="decimal" value={f[t.cle] ?? String(t.valeur)} onChange={(e) => setF({ ...f, [t.cle]: e.target.value })} />
            </label>
          ))}
          <DialogFooter><Button type="button" variant="outline" onClick={fermer}>Annuler</Button><Button type="submit">Enregistrer</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/** Bulletin de paie imprimable (A4), toujours en clair. */
export function BulletinPaie() {
  const { id } = useParams();
  const { data: b, isError } = useQuery({ queryKey: ["bulletin-paie", id], queryFn: () => api<Detail>(`/api/paie/bulletins/${id}`) });
  if (isError) return <p className="p-8 text-center text-muted-foreground">Bulletin introuvable ou accès refusé.</p>;
  if (!b) return <p className="p-8 text-center text-muted-foreground">Chargement…</p>;
  const gains = b.lignes.filter((l) => l.gain);
  const retenues = b.lignes.filter((l) => l.salarie || l.employeur);
  return (
    <div className="clair min-h-dvh bg-background p-4 md:p-10">
      <div className="no-print mx-auto mb-4 flex max-w-2xl justify-end gap-2">
        <Button variant="secondary" onClick={() => window.close()}>Fermer</Button>
        <Button onClick={() => window.print()}><Printer /> Imprimer</Button>
      </div>
      <article className="document relative mx-auto max-w-2xl overflow-hidden rounded-2xl border border-border bg-card p-7 text-[#14201c] shadow-carte">
        {b.statut === "brouillon" ? (
          <div aria-hidden className="pointer-events-none absolute inset-0 flex items-center justify-center">
            <span className="-rotate-[20deg] rounded-xl border-4 border-[#c98a00] px-6 py-2 font-heading text-5xl font-bold text-[#c98a00] opacity-25">PROJET</span>
          </div>
        ) : null}
        <header className="flex items-start justify-between gap-4 border-b-2 border-primary pb-4">
          <div>
            <div className="font-heading text-xl font-semibold">{b.ecole.nom}</div>
            <div className="text-sm text-[#5d6b66]">{[b.ecole.ville, b.ecole.telephone].filter(Boolean).join(" · ")}</div>
          </div>
          <div className="text-right">
            <div className="text-xs font-semibold uppercase tracking-wider text-primary">{b.a_l_heure ? "État de vacations" : "Bulletin de paie"}</div>
            <div className="font-heading text-lg font-semibold capitalize">{b.libelle_mois}</div>
          </div>
        </header>
        <dl className="mt-5 grid grid-cols-[auto_1fr_auto_1fr] gap-x-4 gap-y-1.5 text-sm">
          <dt className="text-[#5d6b66]">Nom</dt><dd className="font-semibold">{b.nom}</dd>
          <dt className="text-[#5d6b66]">Fonction</dt><dd>{b.fonction || "—"}</dd>
          <dt className="text-[#5d6b66]">Contrat</dt><dd>{b.contrat_libelle}</dd>
          <dt className="text-[#5d6b66]">Embauche</dt><dd>{b.date_embauche ? date(b.date_embauche) : "—"}</dd>
          {b.a_l_heure ? null : <><dt className="text-[#5d6b66]">IPRES / CSS</dt><dd>{b.numero_social || "—"}</dd><dt className="text-[#5d6b66]">Parts</dt><dd>{String(b.parts).replace(".", ",")}</dd></>}
        </dl>
        <table className="mt-5 w-full text-sm">
          <thead><tr className="border-b border-border text-left text-xs uppercase tracking-wide text-[#5d6b66]">
            <th className="py-2">Rubrique</th><th className="py-2 pl-3 text-right">Base</th><th className="py-2 pl-3 text-right">Taux</th><th className="py-2 pl-3 text-right">Gain</th><th className="py-2 pl-3 text-right">Retenue</th><th className="py-2 pl-3 text-right">Part employeur</th>
          </tr></thead>
          <tbody>
            {[...gains, ...retenues].map((l, i) => (
              <tr key={i} className="border-b border-border/60">
                <td className="py-1.5">{l.libelle}</td>
                <td className="py-1.5 pl-3 text-right chiffres">{l.base ? l.base.toLocaleString("fr-FR") : ""}</td>
                <td className="py-1.5 pl-3 text-right chiffres">{l.taux && l.salarie ? `${String(l.taux).replace(".", ",")} %` : ""}</td>
                <td className="py-1.5 pl-3 text-right chiffres">{l.gain ? l.gain.toLocaleString("fr-FR") : ""}</td>
                <td className="py-1.5 pl-3 text-right chiffres">{l.salarie ? l.salarie.toLocaleString("fr-FR") : ""}</td>
                <td className="py-1.5 pl-3 text-right chiffres text-[#5d6b66]">{l.employeur ? l.employeur.toLocaleString("fr-FR") : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="mt-5 flex items-end justify-between gap-4">
          <div className="text-xs text-[#5d6b66]">
            <div>Salaire brut : <span className="chiffres">{fcfa(b.brut)}</span> · charges de l'employeur : <span className="chiffres">{fcfa(b.charges_patronales)}</span></div>
            {b.statut === "paye" ? <div>Payé le {date(b.paye_le)} par {MOYENS[b.moyen] ?? b.moyen}{b.reference ? ` · réf. ${b.reference}` : ""}</div> : null}
            {b.note ? <div>Note : {b.note}</div> : null}
          </div>
          <div className="rounded-xl bg-primary px-5 py-3 text-right text-primary-foreground">
            <div className="text-xs uppercase tracking-wide opacity-80">Net à payer</div>
            <div className="font-heading text-2xl font-semibold chiffres">{fcfa(b.net)}</div>
          </div>
        </div>
        <footer className="mt-8 grid grid-cols-2 gap-8 text-xs text-[#5d6b66]">
          <div>L'employeur{b.valide_par ? ` — validé par ${b.valide_par}` : ""}<div className="mt-10 border-t border-border" /></div>
          <div>Le salarié (reçu pour solde)<div className="mt-10 border-t border-border" /></div>
        </footer>
      </article>
    </div>
  );
}
