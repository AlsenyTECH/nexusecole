import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { CalendarDays, ChevronLeft, ChevronRight, Clock, MapPin, Plus, Settings2, Wand2 } from "lucide-react";
import { toast } from "sonner";
import { Champ, Choix, EnTete, Section } from "@/components/design";
import { PlanifierEvaluation } from "@/components/PlanifierEvaluation";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, messageErreur, patch, type Page } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { aujourdhui, date } from "@/lib/format";
import { useAnneeActive, useClasses, usePeriodes, useRafraichir } from "@/lib/requetes";
import type { Cours, Evaluation } from "@/lib/types";
import { cn } from "@/lib/utils";

const JOURS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi"];
const iso = (d: Date) => d.toLocaleDateString("sv-SE");

function lundiDe(jour: string) {
  const d = new Date(`${jour}T00:00:00`);
  d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
  return d;
}

type Regles = { max_evaluations_jour: number; max_devoirs_semaine: number; delai_annonce_jours: number };

/** Calendrier des devoirs et compositions de toute l'école (ou d'une classe), semaine par semaine. */
export function CalendrierEvaluations() {
  const { peut } = useAuth();
  const rafraichir = useRafraichir();
  const { annee } = useAnneeActive();
  const { data: classes } = useClasses(annee?.id);
  const { data: periodes } = usePeriodes(annee?.id);
  const [classe, setClasse] = useState("");
  const [lundi, setLundi] = useState(() => lundiDe(aujourdhui()));
  const [planifier, setPlanifier] = useState(false);
  const [reglages, setReglages] = useState(false);
  const jours = useMemo(() => JOURS.map((_, i) => { const d = new Date(lundi); d.setDate(d.getDate() + i); return iso(d); }), [lundi]);

  const { data: evaluations } = useQuery({
    queryKey: ["evaluations", "calendrier", classe, jours[0]],
    queryFn: async () => (await api<Page<Evaluation>>(`/api/evaluations?page_size=500&debut=${jours[0]}&fin=${jours[5]}${classe ? `&classe=${classe}` : ""}`)).results,
  });
  const { data: mesCours } = useQuery({ queryKey: ["mes-cours"], queryFn: () => api<Cours[]>("/api/cours/mes-cours") });

  const decaler = (semaines: number) => setLundi((l) => { const d = new Date(l); d.setDate(d.getDate() + 7 * semaines); return d; });
  // Une épreuve commune (même matière, même heure, même titre) n'apparaît qu'une fois, avec la liste de ses classes
  const parJour = (j: string) => {
    const groupes = new Map<string, Evaluation & { classes: string[] }>();
    for (const e of (evaluations ?? []).filter((x) => x.date === j)) {
      const cle = [e.matiere_nom, e.titre, e.type, e.heure_debut, e.heure_fin].join("|");
      const g = groupes.get(cle);
      if (g) g.classes.push(e.classe_nom);
      else groupes.set(cle, { ...e, classes: [e.classe_nom] });
    }
    return [...groupes.values()];
  };
  const total = evaluations?.length ?? 0;
  const compositions = evaluations?.filter((e) => e.type === "composition").length ?? 0;

  return (
    <div className="space-y-6">
      <EnTete titre="Calendrier des évaluations"
        sousTitre="Devoirs et compositions de la semaine. Les conflits (même heure, trop d'épreuves le même jour, jours fériés) sont bloqués à la planification."
        actions={<>
          {peut("scolarite.parametrer") ? <Button variant="secondary" onClick={() => setReglages(true)}><Settings2 /> Règles</Button> : null}
          {peut("notes.valider") ? <Button variant="secondary" asChild><Link to="/evaluations/compositions"><Wand2 /> Planifier les compositions</Link></Button> : null}
          {mesCours?.length ? <Button onClick={() => setPlanifier(true)}><Plus /> Planifier un devoir</Button> : null}
        </>} />

      <div className="flex flex-wrap items-center gap-2">
        <div className="flex items-center rounded-lg border bg-card">
          <Button size="icon" variant="ghost" aria-label="Semaine précédente" onClick={() => decaler(-1)}><ChevronLeft /></Button>
          <button className="px-2 text-sm font-medium" onClick={() => setLundi(lundiDe(aujourdhui()))}>
            Semaine du {date(jours[0], { day: "numeric", month: "long" })}
          </button>
          <Button size="icon" variant="ghost" aria-label="Semaine suivante" onClick={() => decaler(1)}><ChevronRight /></Button>
        </div>
        <Choix value={classe} onChange={(e) => setClasse(e.target.value)} className="h-10 w-48" aria-label="Classe">
          <option value="">Toutes les classes</option>
          {classes?.map((c) => <option key={c.id} value={c.id}>{c.nom}</option>)}
        </Choix>
        <span className="ml-auto text-sm text-muted-foreground">{total} évaluation{total > 1 ? "s" : ""}{compositions ? ` dont ${compositions} composition${compositions > 1 ? "s" : ""}` : ""}</span>
      </div>

      <div className="grid gap-3 md:grid-cols-3 xl:grid-cols-6">
        {jours.map((j, i) => {
          const liste = parJour(j);
          const auj = j === aujourdhui();
          return (
            <div key={j} className={cn("flex min-h-36 flex-col rounded-xl border bg-card shadow-carte", auj && "border-primary ring-1 ring-primary/30")}>
              <div className={cn("flex items-baseline justify-between border-b px-3 py-2", auj && "bg-primary-soft")}>
                <span className="text-sm font-semibold">{JOURS[i]}</span>
                <span className="text-xs text-muted-foreground">{date(j, { day: "numeric", month: "short" })}</span>
              </div>
              <div className="flex-1 space-y-2 p-2">
                {liste.length ? liste.map((e) => (
                  <div key={e.id} className={cn("rounded-lg border-l-4 px-2.5 py-2 text-xs",
                    e.type === "composition" ? "border-l-[#6d4fd1] bg-[#f1edfc]" : "border-l-[#3b6fc4] bg-[#eaf1fc]")}>
                    <div className="flex items-center justify-between gap-1">
                      <span className="font-semibold leading-tight text-foreground">{e.matiere_nom}</span>
                      {e.type === "composition" ? <span className="text-[10px] font-semibold uppercase tracking-wide text-[#6d4fd1]">Compo</span> : null}
                    </div>
                    {!classe ? <div className="mt-1 flex flex-wrap gap-1">{e.classes.map((c) => <span key={c} className="rounded bg-white/80 px-1.5 font-medium">{c}</span>)}</div> : null}
                    <div className="mt-0.5 text-muted-foreground">{e.titre}</div>
                    <div className="mt-1 flex flex-wrap gap-x-2 text-muted-foreground">
                      {e.heure_debut ? <span className="inline-flex items-center gap-1"><Clock className="size-3" />{e.heure_debut.slice(0, 5)}–{e.heure_fin?.slice(0, 5)}</span> : null}
                      {e.salle ? <span className="inline-flex items-center gap-1"><MapPin className="size-3" />{e.salle}</span> : null}
                    </div>
                    {e.programme ? <div className="mt-1 text-foreground/80">📖 {e.programme}</div> : null}
                  </div>
                )) : <p className="pt-6 text-center text-xs text-muted-foreground/70">—</p>}
              </div>
            </div>
          );
        })}
      </div>

      {evaluations && !total ? (
        <Section titre="Rien de prévu cette semaine">
          <p className="flex items-center gap-2 p-4 text-sm text-muted-foreground"><CalendarDays className="size-4" /> Passez à la semaine suivante ou planifiez un devoir : les familles le voient aussitôt dans leur espace.</p>
        </Section>
      ) : null}

      <PlanifierEvaluation ouvert={planifier} fermer={() => setPlanifier(false)} cours={null} choixCours={mesCours} periodes={periodes}
        apres={(ev) => { rafraichir("evaluations"); setLundi(lundiDe(ev.date)); }} />
      {reglages ? <ReglesDialog fermer={() => setReglages(false)} /> : null}
    </div>
  );
}

function ReglesDialog({ fermer }: { fermer: () => void }) {
  const { data } = useQuery({ queryKey: ["parametres-pedagogie"], queryFn: () => api<Regles>("/api/pedagogie/parametres") });
  const [f, setF] = useState<Regles | null>(null);
  const r = f ?? data;
  async function enregistrer() {
    try {
      await patch("/api/pedagogie/parametres", r);
      toast.success("Règles enregistrées");
      fermer();
    } catch (e) {
      toast.error(messageErreur(e));
    }
  }
  if (!r) return null;
  const champ = (k: keyof Regles) => ({ type: "number", min: 0, max: 10, value: r[k], onChange: (e: { target: { value: string } }) => setF({ ...r, [k]: Number(e.target.value) }) });
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/40 p-4" onClick={fermer}>
      <div className="w-full max-w-md space-y-4 rounded-2xl bg-card p-5 shadow-xl" onClick={(e) => e.stopPropagation()}>
        <h2 className="text-lg font-semibold">Règles de planification</h2>
        <Champ label="Évaluations au plus par jour et par classe" aide="Au-delà : refusé (la direction peut passer outre)."><Input {...champ("max_evaluations_jour")} /></Champ>
        <Champ label="Devoirs au plus par semaine et par classe" aide="Au-delà : simple alerte."><Input {...champ("max_devoirs_semaine")} /></Champ>
        <Champ label="Délai d'annonce minimal d'un devoir (jours)" aide="En dessous : simple alerte."><Input {...champ("delai_annonce_jours")} /></Champ>
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={fermer}>Annuler</Button><Button onClick={enregistrer}>Enregistrer</Button></div>
      </div>
    </div>
  );
}
