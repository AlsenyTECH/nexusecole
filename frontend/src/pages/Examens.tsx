import { useEffect, useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Award, ClipboardList, DoorOpen, FileBadge, Plus, Printer, Shuffle, Trash2, Users } from "lucide-react";
import { toast } from "sonner";
import { Champ, Choix, EnTete, Indicateur, Liste, Pastille, Section, Squelette } from "@/components/design";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { api, messageErreur, patch, post, remplacer, supprimer } from "@/lib/api";
import { useRafraichir } from "@/lib/requetes";
import { cn } from "@/lib/utils";

type Epreuve = { id?: number; matiere: number; matiere_nom?: string; coefficient: number | string; sur: number | string; date: string | null; heure_debut: string | null; duree_minutes: number | string; notes?: number };
type Salle = { id?: number; nom: string; places: number | string; surveillants: string; occupes?: number };
type Session = {
  id: number; nom: string; type: string; type_libelle: string; statut: "preparation" | "en_cours" | "publiee"; statut_libelle: string;
  anonymat: boolean; seuil: number; classes: { id: number; nom: string }[]; candidats: number; avancement: { attendu: number; saisi: number };
  epreuves?: Epreuve[]; salles?: Salle[]; sans_place?: number;
};
type Sessions = { sessions: Session[]; classes: { id: number; nom: string; niveau: string }[]; matieres: { id: number; nom: string }[]; peut_gerer: boolean };
type Place = { table: number; anonymat: string; salle: string; nom: string; matricule: string; classe: string };
type Feuille = { epreuve: { id: number; matiere: string; sur: number; session: string }; anonyme: boolean; verrouillee: boolean; lignes: { candidat: number; repere: string; nom: string; classe: string; valeur: number | null; absent: boolean }[] };
type Ligne = { candidat: number; table: number; nom: string; classe: string; moyenne: number | null; admis: boolean; mention: string; rang?: number; manquantes: number; absences: number };
type Resultats = {
  lignes: Ligne[];
  synthese: { candidats: number; classes: number; admis: number; taux: number | null; moyenne: number | null; filles: number | null; garcons: number | null;
    mentions: Record<string, number>; par_classe: { classe: string; candidats: number; taux: number | null }[];
    par_matiere: { epreuve: number; matiere: string; coefficient: number; moyenne: number | null; sous_la_moyenne: number; notes: number }[] };
};

const TON = { preparation: "gris", en_cours: "or", publiee: "vert" } as const;
const TYPES = [["bfem", "BFEM blanc"], ["bac", "Baccalauréat blanc"], ["cfee", "CFEE blanc"], ["autre", "Autre examen blanc"]];
const pct = (v: number | null) => (v == null ? "—" : `${v} %`);

/** Examens blancs : épreuves, salles, placement et anonymat, saisie des notes, résultats. */
export function Examens() {
  const { data } = useQuery({ queryKey: ["examens"], queryFn: () => api<Sessions>("/api/examens") });
  const rafraichir = useRafraichir();
  const [ouverte, setOuverte] = useState<number | null>(null);
  const [creation, setCreation] = useState<{ nom: string; type: string; classes: number[]; anonymat: boolean } | null>(null);
  const [occupe, setOccupe] = useState(false);

  async function creer(e: FormEvent) {
    e.preventDefault();
    if (!creation) return;
    setOccupe(true);
    try {
      const s = await post<Session>("/api/examens", creation);
      toast.success("Session créée. Les épreuves reprennent les matières et coefficients des classes.");
      setCreation(null); rafraichir("examens"); setOuverte(s.id);
    } catch (err) { toast.error(messageErreur(err)); } finally { setOccupe(false); }
  }

  if (!data) return <Squelette lignes={4} />;
  if (ouverte != null) return <FicheSession id={ouverte} ref_={data} retour={() => { setOuverte(null); rafraichir("examens"); }} />;
  return (
    <div className="space-y-6">
      <EnTete titre="Examens blancs" sousTitre="Comme le jour de l'examen : salles, numéros de table, copies anonymes, puis les résultats et les taux de réussite."
        actions={data.peut_gerer ? <Button onClick={() => setCreation({ nom: "", type: "bfem", classes: [], anonymat: true })}><Plus /> Nouvelle session</Button> : undefined} />
      {!data.sessions.length ? <EmptyState icon={FileBadge} title="Aucune session cette année" description={data.peut_gerer ? "Créez la première session : choisissez les classes, le reste se prépare en quelques minutes." : "La direction des études n'a pas encore ouvert de session."} />
        : (
          <Liste>
            {data.sessions.map((s) => (
              <button key={s.id} type="button" onClick={() => setOuverte(s.id)} className="flex w-full flex-wrap items-center gap-3 p-4 text-left transition-colors hover:bg-muted/50">
                <span className="inline-flex size-10 shrink-0 items-center justify-center rounded-xl bg-primary-soft text-primary"><FileBadge className="size-5" /></span>
                <span className="min-w-0 flex-1">
                  <span className="block font-semibold">{s.nom}</span>
                  <span className="block text-sm text-muted-foreground">{s.classes.map((c) => c.nom).join(", ")} · {s.candidats} candidat(s) · {s.avancement.saisi}/{s.avancement.attendu} notes</span>
                </span>
                <Pastille ton={TON[s.statut]}>{s.statut_libelle}</Pastille>
              </button>
            ))}
          </Liste>
        )}
      <Dialog open={creation !== null} onOpenChange={(o) => !o && setCreation(null)}>
        <DialogContent>
          <DialogHeader><DialogTitle>Nouvelle session d'examen blanc</DialogTitle><DialogDescription>Les élèves des classes choisies deviennent les candidats.</DialogDescription></DialogHeader>
          {creation ? (
            <form onSubmit={creer} className="space-y-4">
              <Champ label="Nom"><Input required placeholder="BFEM blanc de mars" value={creation.nom} onChange={(e) => setCreation({ ...creation, nom: e.target.value })} /></Champ>
              <Champ label="Examen préparé"><Choix value={creation.type} onChange={(e) => setCreation({ ...creation, type: e.target.value })}>{TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Choix></Champ>
              <Champ label="Classes concernées">
                <div className="flex flex-wrap gap-2">
                  {data.classes.map((c) => {
                    const choisi = creation.classes.includes(c.id);
                    return (
                      <button key={c.id} type="button" aria-pressed={choisi} onClick={() => setCreation({ ...creation, classes: choisi ? creation.classes.filter((x) => x !== c.id) : [...creation.classes, c.id] })}
                        className={cn("rounded-full border px-3 py-1 text-sm font-medium", choisi ? "border-primary bg-primary text-primary-foreground" : "border-border bg-card text-muted-foreground")}>{c.nom}</button>
                    );
                  })}
                </div>
              </Champ>
              <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-0.5 size-4" checked={creation.anonymat} onChange={(e) => setCreation({ ...creation, anonymat: e.target.checked })} />
                <span>Copies anonymes : les correcteurs voient un numéro, pas le nom de l'élève.</span></label>
              <DialogFooter><Button type="button" variant="secondary" onClick={() => setCreation(null)}>Annuler</Button><Button type="submit" disabled={occupe || !creation.classes.length}>Créer</Button></DialogFooter>
            </form>
          ) : null}
        </DialogContent>
      </Dialog>
    </div>
  );
}

const ONGLETS = [{ id: "organisation", libelle: "Épreuves et salles" }, { id: "placement", libelle: "Placement" }, { id: "notes", libelle: "Notes" }, { id: "resultats", libelle: "Résultats" }];

function FicheSession({ id, ref_, retour }: { id: number; ref_: Sessions; retour: () => void }) {
  const { data: s } = useQuery({ queryKey: ["examens", id], queryFn: () => api<Session>(`/api/examens/${id}`) });
  const rafraichir = useRafraichir();
  const [onglet, setOnglet] = useState(ref_.peut_gerer ? "organisation" : "notes");
  if (!s) return <Squelette lignes={5} />;
  const onglets = ref_.peut_gerer ? ONGLETS : ONGLETS.filter((o) => o.id === "notes");
  const agir = async (fn: () => Promise<unknown>, message: string) => {
    try { await fn(); toast.success(message); rafraichir("examens"); } catch (err) { toast.error(messageErreur(err)); }
  };
  return (
    <div className="space-y-6">
      <button type="button" onClick={retour} className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground print:hidden"><ArrowLeft className="size-4" /> Toutes les sessions</button>
      <EnTete titre={s.nom} sousTitre={<span className="flex flex-wrap items-center gap-2">{s.classes.map((c) => c.nom).join(", ")} · {s.candidats} candidat(s) <Pastille ton={TON[s.statut]}>{s.statut_libelle}</Pastille></span>}
        actions={ref_.peut_gerer ? (
          <span className="flex gap-2 print:hidden">
            {s.statut === "publiee"
              ? <Button variant="secondary" onClick={() => confirm("Rouvrir la session ? Les notes redeviennent modifiables.") && agir(() => patch(`/api/examens/${id}`, { statut: "en_cours" }), "Session rouverte.")}>Rouvrir</Button>
              : <Button disabled={!s.avancement.attendu || s.avancement.saisi < s.avancement.attendu} onClick={() => confirm("Publier les résultats ? Les familles sont prévenues et les notes sont verrouillées.") && agir(() => post(`/api/examens/${id}/publier`, {}), "Résultats publiés. Les familles sont prévenues.")}><Award /> Publier les résultats</Button>}
            {!s.avancement.saisi ? <Button variant="ghost" size="icon" aria-label="Supprimer la session" onClick={() => confirm("Supprimer cette session ?") && supprimer(`/api/examens/${id}`).then(retour).catch((e) => toast.error(messageErreur(e)))}><Trash2 /></Button> : null}
          </span>
        ) : undefined} />
      <nav className="-mx-4 flex gap-1 overflow-x-auto px-4 md:mx-0 md:px-0 print:hidden" aria-label="Session">
        {onglets.map((o) => (
          <button key={o.id} type="button" onClick={() => setOnglet(o.id)} aria-current={o.id === onglet ? "page" : undefined}
            className={cn("inline-flex shrink-0 rounded-full border px-3.5 py-1.5 text-sm font-medium transition-colors",
              o.id === onglet ? "border-primary bg-primary text-primary-foreground" : "border-border bg-card text-muted-foreground hover:text-foreground")}>{o.libelle}</button>
        ))}
      </nav>
      {onglet === "organisation" ? <Organisation s={s} matieres={ref_.matieres} /> : onglet === "placement" ? <Placement s={s} /> : onglet === "notes" ? <Notes s={s} /> : <ResultatsVue s={s} />}
    </div>
  );
}

function Organisation({ s, matieres }: { s: Session; matieres: Sessions["matieres"] }) {
  const rafraichir = useRafraichir();
  const [epreuves, setEpreuves] = useState<Epreuve[]>(s.epreuves ?? []);
  const [salles, setSalles] = useState<Salle[]>(s.salles ?? []);
  const [occupe, setOccupe] = useState(false);
  useEffect(() => { setEpreuves(s.epreuves ?? []); setSalles(s.salles ?? []); }, [s]);
  const fige = s.statut === "publiee";
  const libres = matieres.filter((m) => !epreuves.some((e) => e.matiere === m.id));
  const places = salles.reduce((n, x) => n + (Number(x.places) || 0), 0);
  async function enregistrer() {
    setOccupe(true);
    try { await patch(`/api/examens/${s.id}`, { epreuves, salles }); toast.success("Organisation enregistrée."); rafraichir("examens"); }
    catch (err) { toast.error(messageErreur(err)); } finally { setOccupe(false); }
  }
  const maj = (i: number, c: Partial<Epreuve>) => setEpreuves(epreuves.map((e, k) => (k === i ? { ...e, ...c } : e)));
  const majS = (i: number, c: Partial<Salle>) => setSalles(salles.map((e, k) => (k === i ? { ...e, ...c } : e)));
  return (
    <div className="space-y-6">
      <Section titre="Épreuves" action={!fige && libres.length ? (
        <Choix value="" className="h-9 w-auto" aria-label="Ajouter une épreuve" onChange={(e) => e.target.value && setEpreuves([...epreuves, { matiere: Number(e.target.value), matiere_nom: libres.find((m) => m.id === Number(e.target.value))?.nom, coefficient: 1, sur: 20, date: null, heure_debut: null, duree_minutes: 120 }])}>
          <option value="">+ Ajouter une matière</option>{libres.map((m) => <option key={m.id} value={m.id}>{m.nom}</option>)}
        </Choix>) : undefined}>
        {!epreuves.length ? <p className="text-sm text-muted-foreground">Aucune épreuve. Ajoutez les matières de l'examen.</p> : (
          <Liste>
            {epreuves.map((e, i) => (
              <div key={e.matiere} className="grid items-end gap-3 p-4 sm:grid-cols-[1.4fr_repeat(5,minmax(0,1fr))_auto]">
                <span className="self-center font-semibold">{e.matiere_nom}{e.notes ? <span className="block text-xs font-normal text-muted-foreground">{e.notes} note(s) saisie(s)</span> : null}</span>
                <Champ label="Coefficient"><Input type="number" min="0.5" step="0.5" disabled={fige} value={e.coefficient} onChange={(x) => maj(i, { coefficient: x.target.value })} /></Champ>
                <Champ label="Noté sur"><Input type="number" min="1" disabled={fige} value={e.sur} onChange={(x) => maj(i, { sur: x.target.value })} /></Champ>
                <Champ label="Date"><Input type="date" disabled={fige} value={e.date ?? ""} onChange={(x) => maj(i, { date: x.target.value || null })} /></Champ>
                <Champ label="Heure"><Input type="time" disabled={fige} value={(e.heure_debut ?? "").slice(0, 5)} onChange={(x) => maj(i, { heure_debut: x.target.value || null })} /></Champ>
                <Champ label="Durée (min)"><Input type="number" min="15" step="15" disabled={fige} value={e.duree_minutes} onChange={(x) => maj(i, { duree_minutes: x.target.value })} /></Champ>
                {!fige && !e.notes ? <Button size="icon" variant="ghost" aria-label={`Retirer ${e.matiere_nom}`} onClick={() => setEpreuves(epreuves.filter((_, k) => k !== i))}><Trash2 /></Button> : <span />}
              </div>
            ))}
          </Liste>
        )}
      </Section>
      <Section titre="Salles" action={!fige ? <Button size="sm" variant="secondary" onClick={() => setSalles([...salles, { nom: `Salle ${salles.length + 1}`, places: 30, surveillants: "" }])}><Plus /> Salle</Button> : undefined}>
        <p className={cn("text-sm", places < s.candidats ? "font-medium text-destructive" : "text-muted-foreground")}>{places} place(s) pour {s.candidats || "les"} candidat(s){places < s.candidats ? " : il en manque." : "."}</p>
        {salles.length ? (
          <Liste>
            {salles.map((x, i) => (
              <div key={i} className="grid items-end gap-3 p-4 sm:grid-cols-[1fr_7rem_1.5fr_auto]">
                <Champ label="Salle"><Input disabled={fige} value={x.nom} onChange={(e) => majS(i, { nom: e.target.value })} /></Champ>
                <Champ label="Places"><Input type="number" min="1" disabled={fige} value={x.places} onChange={(e) => majS(i, { places: e.target.value })} /></Champ>
                <Champ label="Surveillants"><Input disabled={fige} placeholder="M. Diop, Mme Sarr" value={x.surveillants} onChange={(e) => majS(i, { surveillants: e.target.value })} /></Champ>
                {!fige ? <Button size="icon" variant="ghost" aria-label={`Retirer ${x.nom}`} onClick={() => setSalles(salles.filter((_, k) => k !== i))}><Trash2 /></Button> : <span />}
              </div>
            ))}
          </Liste>
        ) : null}
      </Section>
      {!fige ? <Button disabled={occupe} onClick={enregistrer}>Enregistrer l'organisation</Button> : null}
    </div>
  );
}

function Placement({ s }: { s: Session }) {
  const rafraichir = useRafraichir();
  const { data } = useQuery({ queryKey: ["examens", s.id, "placement"], queryFn: () => api<Place[]>(`/api/examens/${s.id}/placement`) });
  const [occupe, setOccupe] = useState(false);
  async function placer() {
    if (data?.length && !confirm("Refaire le placement ? Les numéros de table et d'anonymat changent.")) return;
    setOccupe(true);
    try {
      const r = await post<{ candidats: number; sans_place: number }>(`/api/examens/${s.id}/placer`, {});
      r.sans_place ? toast.warning(`${r.candidats} candidats placés, mais ${r.sans_place} sans salle : ajoutez des places.`) : toast.success(`${r.candidats} candidats placés.`);
      rafraichir("examens");
    } catch (err) { toast.error(messageErreur(err)); } finally { setOccupe(false); }
  }
  if (!data) return <Squelette lignes={5} />;
  const salles = [...new Set(data.map((p) => p.salle))];
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap gap-2 print:hidden">
        {s.statut !== "publiee" && !s.avancement.saisi ? <Button disabled={occupe} onClick={placer}><Shuffle /> {data.length ? "Refaire le placement" : "Placer les candidats"}</Button> : null}
        {data.length ? <Button variant="secondary" onClick={() => window.print()}><Printer /> Imprimer les listes d'émargement</Button> : null}
      </div>
      {!data.length ? <EmptyState icon={Users} title="Candidats pas encore placés" description="Indiquez les salles, puis lancez le placement : ordre alphabétique toutes classes confondues, numéros de table continus." />
        : salles.map((salle) => (
          <Section key={salle} titre={salle ? `${salle} · ${data.filter((p) => p.salle === salle).length} candidat(s)` : "Sans salle (places insuffisantes)"} className="break-inside-avoid-page print:break-after-page">
            <div className="overflow-x-auto rounded-xl border border-border/80 bg-card">
              <table className="w-full text-sm">
                <thead className="text-left text-xs uppercase tracking-wide text-muted-foreground"><tr><th className="p-3">Table</th><th className="p-3">Nom et prénom</th><th className="p-3">Classe</th><th className="p-3">Matricule</th><th className="p-3 print:hidden">Anonymat</th><th className="hidden p-3 print:table-cell">Signature</th></tr></thead>
                <tbody className="divide-y divide-border/70">
                  {data.filter((p) => p.salle === salle).map((p) => (
                    <tr key={p.table}><td className="p-3 font-semibold tabular-nums">{p.table}</td><td className="p-3">{p.nom}</td><td className="p-3">{p.classe}</td><td className="p-3 tabular-nums">{p.matricule}</td><td className="p-3 tabular-nums print:hidden">{p.anonymat}</td><td className="hidden w-40 p-3 print:table-cell" /></tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Section>
        ))}
    </div>
  );
}

function Notes({ s }: { s: Session }) {
  const [epreuve, setEpreuve] = useState<number | null>(s.epreuves?.[0]?.id ?? null);
  const { data } = useQuery({ queryKey: ["examens", s.id, "notes", epreuve], queryFn: () => api<Feuille>(`/api/epreuves/${epreuve}/notes`), enabled: epreuve != null });
  const rafraichir = useRafraichir();
  const [saisie, setSaisie] = useState<Record<number, { valeur: string; absent: boolean }>>({});
  const [occupe, setOccupe] = useState(false);
  useEffect(() => { if (data) setSaisie(Object.fromEntries(data.lignes.map((l) => [l.candidat, { valeur: l.valeur == null ? "" : String(l.valeur), absent: l.absent }]))); }, [data]);
  async function enregistrer() {
    if (!data) return;
    setOccupe(true);
    try {
      await remplacer(`/api/epreuves/${data.epreuve.id}/notes`, { notes: Object.entries(saisie).map(([c, v]) => ({ candidat: Number(c), valeur: v.absent ? null : v.valeur, absent: v.absent })) });
      toast.success("Notes enregistrées."); rafraichir("examens");
    } catch (err) { toast.error(messageErreur(err)); } finally { setOccupe(false); }
  }
  if (!s.epreuves?.length) return <EmptyState icon={ClipboardList} title="Aucune épreuve" description="La direction des études doit d'abord définir les épreuves." />;
  if (!s.candidats) return <EmptyState icon={Users} title="Candidats pas encore placés" description="La saisie s'ouvre une fois le placement fait." />;
  return (
    <div className="space-y-4">
      <Choix value={epreuve ?? ""} onChange={(e) => setEpreuve(Number(e.target.value))} className="max-w-sm" aria-label="Épreuve">
        {s.epreuves.map((e) => <option key={e.id} value={e.id}>{e.matiere_nom} · {e.notes ?? 0}/{s.candidats} notes</option>)}
      </Choix>
      {!data ? <Squelette lignes={5} /> : (
        <>
          <p className="text-sm text-muted-foreground">{data.anonyme ? "Copies anonymes : saisissez la note en face du numéro inscrit sur la copie." : "Saisie par numéro de table."} Noté sur {data.epreuve.sur}.</p>
          <Liste>
            {data.lignes.map((l) => {
              const v = saisie[l.candidat] ?? { valeur: "", absent: false };
              return (
                <div key={l.candidat} className="flex items-center gap-3 px-4 py-2.5">
                  <span className="w-16 font-semibold tabular-nums">{data.anonyme ? "N° " : "T. "}{l.repere}</span>
                  <span className="min-w-0 flex-1 truncate text-sm">{l.nom}{l.classe ? <span className="text-muted-foreground"> · {l.classe}</span> : null}</span>
                  <Input type="number" inputMode="decimal" min="0" max={data.epreuve.sur} step="0.25" className="w-24" aria-label={`Note ${l.repere}`} disabled={data.verrouillee || v.absent}
                    value={v.absent ? "" : v.valeur} onChange={(e) => setSaisie({ ...saisie, [l.candidat]: { ...v, valeur: e.target.value } })} />
                  <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" className="size-4" disabled={data.verrouillee} checked={v.absent} onChange={(e) => setSaisie({ ...saisie, [l.candidat]: { ...v, absent: e.target.checked } })} /> Absent</label>
                </div>
              );
            })}
          </Liste>
          {data.verrouillee ? <p className="text-sm text-muted-foreground">Résultats publiés : les notes sont verrouillées.</p> : <Button disabled={occupe} onClick={enregistrer}>Enregistrer les notes</Button>}
        </>
      )}
    </div>
  );
}

function ResultatsVue({ s }: { s: Session }) {
  const { data } = useQuery({ queryKey: ["examens", s.id, "resultats"], queryFn: () => api<Resultats>(`/api/examens/${s.id}/resultats`) });
  if (!data) return <Squelette lignes={6} />;
  const y = data.synthese;
  if (!y.candidats) return <EmptyState icon={Award} title="Pas encore de résultats" description="Placez les candidats et saisissez les notes." />;
  return (
    <div className="space-y-6">
      <div className="grid gap-3 sm:grid-cols-4">
        <Indicateur icone={Award} valeur={pct(y.taux)} libelle="Taux de réussite" detail={`${y.admis} admis sur ${y.classes} classés (seuil ${s.seuil}/20)`} />
        <Indicateur icone={ClipboardList} valeur={y.moyenne ?? "—"} libelle="Moyenne générale" detail="sur 20" ton="bleu" />
        <Indicateur icone={Users} valeur={`${pct(y.filles)} · ${pct(y.garcons)}`} libelle="Filles · Garçons" detail="taux de réussite" ton="rose" />
        <Indicateur icone={DoorOpen} valeur={y.candidats - y.classes} libelle="Non classés" detail="copies manquantes" ton="or" />
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <Section titre="Par matière">
          <Liste>
            {y.par_matiere.map((m) => (
              <div key={m.epreuve} className="flex items-center gap-3 px-4 py-3">
                <span className="min-w-0 flex-1"><span className="block font-medium">{m.matiere}</span><span className="block text-xs text-muted-foreground">coef. {m.coefficient} · {m.sous_la_moyenne} sous la moyenne sur {m.notes}</span></span>
                <span className="w-28"><span className="block h-2 overflow-hidden rounded-full bg-muted"><span className={cn("block h-full rounded-full", (m.moyenne ?? 0) >= 10 ? "bg-primary" : "bg-destructive")} style={{ width: `${((m.moyenne ?? 0) / 20) * 100}%` }} /></span></span>
                <span className="w-12 text-right font-semibold tabular-nums">{m.moyenne ?? "—"}</span>
              </div>
            ))}
          </Liste>
        </Section>
        <Section titre="Par classe et mentions">
          <Liste>
            {y.par_classe.map((c) => <div key={c.classe} className="flex items-center justify-between px-4 py-3"><span className="font-medium">{c.classe} <span className="text-sm font-normal text-muted-foreground">· {c.candidats} candidat(s)</span></span><span className="font-semibold tabular-nums">{pct(c.taux)}</span></div>)}
            <div className="flex flex-wrap gap-2 px-4 py-3">{Object.entries(y.mentions).map(([nom, n]) => <Pastille key={nom} ton={n ? "vert" : "gris"}>{nom} : {n}</Pastille>)}</div>
          </Liste>
        </Section>
      </div>
      <Section titre="Classement" action={<Button size="sm" variant="secondary" className="print:hidden" onClick={() => window.print()}><Printer /> Imprimer</Button>}>
        <div className="overflow-x-auto rounded-xl border border-border/80 bg-card">
          <table className="w-full text-sm">
            <thead className="text-left text-xs uppercase tracking-wide text-muted-foreground"><tr><th className="p-3">Rang</th><th className="p-3">Candidat</th><th className="p-3">Classe</th><th className="p-3 text-right">Moyenne</th><th className="p-3">Décision</th></tr></thead>
            <tbody className="divide-y divide-border/70">
              {data.lignes.map((l) => (
                <tr key={l.candidat}>
                  <td className="p-3 font-semibold tabular-nums">{l.rang ?? "—"}</td><td className="p-3">{l.nom}<span className="text-muted-foreground"> · table {l.table}</span></td><td className="p-3">{l.classe}</td>
                  <td className="p-3 text-right font-semibold tabular-nums">{l.moyenne == null ? "—" : l.moyenne.toFixed(2)}</td>
                  <td className="p-3">{l.moyenne == null ? <Pastille ton="gris">{l.manquantes} note(s) manquante(s)</Pastille> : l.admis ? <Pastille ton="vert">Admis{l.mention ? ` · ${l.mention}` : ""}</Pastille> : <Pastille ton="rouge">Non admis</Pastille>}{l.absences ? <span className="ml-2 text-xs text-muted-foreground">{l.absences} absence(s)</span> : null}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>
    </div>
  );
}
