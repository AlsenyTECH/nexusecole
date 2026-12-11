import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowLeft, CheckCircle2, Plus, Sparkles, Trash2, TriangleAlert, Wand2 } from "lucide-react";
import { toast } from "sonner";
import { Champ, Choix, EnTete, Section } from "@/components/design";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { messageErreur, post } from "@/lib/api";
import { date } from "@/lib/format";
import { periodeCourante, useAnneeActive, useClasses, usePeriodes, useRafraichir } from "@/lib/requetes";
import { cn } from "@/lib/utils";

type Epreuve = {
  date: string; heure_debut: string; heure_fin: string; matiere: string; niveau: string; lourde: boolean; duree: number;
  cours: { id: number; classe: number; classe_nom: string }[];
};
type Resultat = { ok: boolean; optimal?: boolean; epreuves: Epreuve[]; jours?: string[]; plages?: [string, string][]; diagnostic: string[] };

const TEINTES = ["#e6eefb", "#f1edfc", "#e2f4e2", "#fdf1d8", "#fbe6e6", "#e0f3f5", "#f3e8de", "#ecebf0"];

/**
 * Planificateur des compositions : la direction choisit la période, les classes, les jours et les plages horaires ;
 * le moteur (CP-SAT) place chaque épreuve sans conflit, les matières lourdes le matin, une charge répartie.
 */
export function PlanificateurCompositions() {
  const nav = useNavigate();
  const rafraichir = useRafraichir();
  const { annee } = useAnneeActive();
  const { data: periodes } = usePeriodes(annee?.id);
  const { data: classes } = useClasses(annee?.id);
  const [periode, setPeriode] = useState<number | null>(null);
  const [niveaux, setNiveaux] = useState<string[]>([]);
  const [debut, setDebut] = useState("");
  const [fin, setFin] = useState("");
  const [plages, setPlages] = useState<[string, string][]>([["08:00", "11:00"], ["11:30", "13:30"], ["15:00", "17:00"]]);
  const [maxJour, setMaxJour] = useState(2);
  const [communes, setCommunes] = useState(true);
  const [samedi, setSamedi] = useState(false);
  const [simult, setSimult] = useState("");
  const [exclus, setExclus] = useState("");
  const [calcul, setCalcul] = useState(false);
  const [res, setRes] = useState<Resultat | null>(null);
  const [envoi, setEnvoi] = useState(false);

  const tousNiveaux = useMemo(() => [...new Set((classes ?? []).map((c) => c.niveau || c.nom))], [classes]);
  const p = periodes?.find((x) => x.id === periode);

  useEffect(() => {
    if (!periodes?.length || periode) return;
    const c = periodeCourante(periodes)!;
    setPeriode(c.id);
    // Deux dernières semaines de la période, en évitant les vacances de fin d'année (23 décembre → 2 janvier)
    let f = new Date(`${c.fin}T00:00:00`);
    const noel = (y: number) => [new Date(y, 11, 23), new Date(y + 1, 0, 2)];
    for (const y of [f.getFullYear() - 1, f.getFullYear()]) {
      const [a, b] = noel(y);
      if (a <= f && f <= b) f = new Date(y, 11, 20);
    }
    const d = new Date(f); d.setDate(d.getDate() - 13);
    const vac: string[] = [];
    for (const y of [d.getFullYear(), f.getFullYear()]) {
      const [a, b] = noel(y);
      for (const x = new Date(a); x <= b; x.setDate(x.getDate() + 1)) if (x >= d && x <= f) vac.push(x.toLocaleDateString("sv-SE"));
    }
    if (vac.length) d.setDate(d.getDate() - vac.length);
    setDebut(d.toLocaleDateString("sv-SE")); setFin(f.toLocaleDateString("sv-SE")); setExclus([...new Set(vac)].join(", "));
  }, [periodes, periode]);

  async function calculer() {
    if (!periode) return;
    setCalcul(true); setRes(null);
    try {
      setRes(await post<Resultat>("/api/compositions/planifier", {
        periode, niveaux: niveaux.length ? niveaux : undefined, debut, fin, plages, max_par_jour: maxJour, communes, samedi,
        simultanees_max: simult ? Number(simult) : null,
        jours_exclus: exclus.split(/[\s,;]+/).filter(Boolean),
      }));
    } catch (e) {
      toast.error(messageErreur(e));
    } finally {
      setCalcul(false);
    }
  }

  async function appliquer() {
    if (!res?.ok || !p) return;
    if (!confirm(`Enregistrer ${res.epreuves.reduce((n, e) => n + e.cours.length, 0)} compositions pour le ${p.nom} ? Les compositions de cette période encore sans notes seront remplacées.`)) return;
    setEnvoi(true);
    try {
      const r = await post<{ crees: number }>("/api/compositions/appliquer", { periode, epreuves: res.epreuves });
      toast.success(`${r.crees} compositions enregistrées : professeurs et familles les voient dans leur calendrier.`);
      rafraichir("evaluations");
      nav("/evaluations");
    } catch (e) {
      toast.error(messageErreur(e));
    } finally {
      setEnvoi(false);
    }
  }

  const couleur = useMemo(() => {
    const m = new Map<string, string>();
    res?.epreuves.forEach((e) => { if (!m.has(e.niveau)) m.set(e.niveau, TEINTES[m.size % TEINTES.length]); });
    return m;
  }, [res]);

  return (
    <div className="space-y-6">
      <Link to="/evaluations" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"><ArrowLeft className="size-4" /> Calendrier</Link>
      <EnTete titre="Planifier les compositions" sousTitre="Choisissez la période et les plages horaires : le calendrier est calculé en quelques secondes, sans chevauchement ni surcharge." />

      <Section titre="Paramètres">
        <div className="grid gap-4 p-4 sm:grid-cols-2 lg:grid-cols-4">
          <Champ label="Période">
            <Choix value={periode ?? ""} onChange={(e) => setPeriode(Number(e.target.value))}>
              {periodes?.map((x) => <option key={x.id} value={x.id}>{x.nom}</option>)}
            </Choix>
          </Champ>
          <Champ label="Du"><Input type="date" value={debut} min={p?.debut} max={p?.fin} onChange={(e) => setDebut(e.target.value)} /></Champ>
          <Champ label="Au"><Input type="date" value={fin} min={p?.debut} max={p?.fin} onChange={(e) => setFin(e.target.value)} /></Champ>
          <Champ label="Épreuves au plus par jour"><Choix value={maxJour} onChange={(e) => setMaxJour(Number(e.target.value))}>{[1, 2, 3].map((n) => <option key={n}>{n}</option>)}</Choix></Champ>

          <div className="sm:col-span-2 lg:col-span-4">
            <div className="mb-1.5 text-sm font-medium">Niveaux concernés <span className="font-normal text-muted-foreground">(aucun coché = toute l'école)</span></div>
            <div className="flex flex-wrap gap-1.5">
              {tousNiveaux.map((n) => {
                const actif = niveaux.includes(n);
                return <button key={n} type="button" onClick={() => setNiveaux(actif ? niveaux.filter((x) => x !== n) : [...niveaux, n])}
                  className={cn("rounded-full border px-3 py-1 text-sm", actif ? "border-primary bg-primary text-primary-foreground" : "hover:border-primary")}>{n}</button>;
              })}
            </div>
          </div>

          <div className="sm:col-span-2">
            <div className="mb-1.5 text-sm font-medium">Plages horaires</div>
            <div className="space-y-2">
              {plages.map(([a, b], i) => (
                <div key={i} className="flex items-center gap-2">
                  <Input type="time" value={a} onChange={(e) => setPlages(plages.map((x, j) => j === i ? [e.target.value, x[1]] : x))} className="w-32" />
                  <span className="text-muted-foreground">→</span>
                  <Input type="time" value={b} onChange={(e) => setPlages(plages.map((x, j) => j === i ? [x[0], e.target.value] : x))} className="w-32" />
                  <Button size="icon" variant="ghost" aria-label="Retirer la plage" disabled={plages.length < 2} onClick={() => setPlages(plages.filter((_, j) => j !== i))}><Trash2 /></Button>
                </div>
              ))}
              {plages.length < 6 ? <Button size="sm" variant="secondary" onClick={() => setPlages([...plages, ["15:00", "17:00"]])}><Plus /> Ajouter une plage</Button> : null}
            </div>
          </div>
          <div className="space-y-3 sm:col-span-2">
            <label className="flex items-center justify-between gap-3 text-sm"><span>Épreuves communes à tout un niveau <span className="block text-xs text-muted-foreground">Même sujet, même heure pour les classes du niveau</span></span><Switch checked={communes} onCheckedChange={setCommunes} /></label>
            <label className="flex items-center justify-between gap-3 text-sm"><span>Composer le samedi</span><Switch checked={samedi} onCheckedChange={setSamedi} /></label>
            <Champ label="Classes en composition en même temps, au plus" aide="Selon vos surveillants et salles ; vide = sans limite"><Input type="number" min={1} value={simult} onChange={(e) => setSimult(e.target.value)} /></Champ>
            <Champ label="Jours à exclure" aide="Fêtes religieuses, journées pédagogiques… (AAAA-MM-JJ, séparés par des virgules). Les jours fériés fixes sont déjà exclus."><Input value={exclus} onChange={(e) => setExclus(e.target.value)} placeholder="2027-03-30, 2027-04-01" /></Champ>
          </div>
        </div>
        <div className="flex justify-end border-t p-4">
          <Button size="lg" onClick={calculer} disabled={calcul || !periode || !debut || !fin}><Wand2 /> {calcul ? "Calcul en cours…" : "Calculer le calendrier"}</Button>
        </div>
      </Section>

      {res && !res.ok ? (
        <div className="space-y-2 rounded-xl border border-[#d03b3b]/30 bg-[#fbe6e6] p-4 text-sm text-[#a32b2b]">
          {res.diagnostic.map((d) => <p key={d} className="flex gap-2"><TriangleAlert className="mt-0.5 size-4 shrink-0" />{d}</p>)}
        </div>
      ) : null}

      {res?.ok ? (
        <Section titre={`Proposition : ${res.epreuves.length} épreuves sur ${res.jours?.filter((j) => res.epreuves.some((e) => e.date === j)).length} jours (${new Set(res.epreuves.flatMap((e) => e.cours.map((c) => c.classe))).size} classes)`}
          action={<Button onClick={appliquer} disabled={envoi}><CheckCircle2 /> Enregistrer ce calendrier</Button>}>
          <p className="flex items-center gap-2 border-b px-4 py-2 text-xs text-muted-foreground"><Sparkles className="size-3.5" />
            {res.optimal ? "Meilleur calendrier possible selon les règles." : "Bon calendrier (le calcul s'est arrêté au bout du temps imparti)."} Matières lourdes le matin, au plus {maxJour} épreuve(s) par jour et par classe.</p>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] border-collapse text-sm">
              <thead>
                <tr className="bg-muted/50 text-left text-xs uppercase tracking-wider text-muted-foreground">
                  <th className="w-36 px-3 py-2">Jour</th>
                  {res.plages?.map(([a, b]) => <th key={a} className="px-3 py-2">{a} – {b}</th>)}
                </tr>
              </thead>
              <tbody>
                {res.jours?.filter((j) => res.epreuves.some((e) => e.date === j)).map((j) => (
                  <tr key={j} className="border-t align-top">
                    <td className="px-3 py-2 font-medium first-letter:uppercase">{date(j, { weekday: "long", day: "numeric", month: "short" })}</td>
                    {res.plages?.map(([a]) => (
                      <td key={a} className="space-y-1.5 px-2 py-2">
                        {res.epreuves.filter((e) => e.date === j && e.heure_debut === a).map((e) => (
                          <div key={e.matiere + e.niveau} className="rounded-lg px-2.5 py-1.5" style={{ background: couleur.get(e.niveau) }}>
                            <div className="font-semibold">{e.matiere}{e.lourde ? " ★" : ""}</div>
                            <div className="text-xs text-muted-foreground">{e.heure_debut}–{e.heure_fin} · {e.cours.map((c) => c.classe_nom).join(", ")}</div>
                          </div>
                        ))}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="border-t px-4 py-2 text-xs text-muted-foreground">★ matière à fort coefficient (placée de préférence le matin, jamais deux le même jour si possible).</p>
        </Section>
      ) : null}
    </div>
  );
}
