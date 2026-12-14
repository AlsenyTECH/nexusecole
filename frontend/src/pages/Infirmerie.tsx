import { useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { HeartPulse, X } from "lucide-react";
import { toast } from "sonner";
import { Champ, Choix, EnTete, Liste, Pastille, Section } from "@/components/design";
import { ChoixEleve, heure, type EleveCourt } from "@/components/VieScolaire";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { api, messageErreur, post } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { aujourdhui } from "@/lib/format";
import { useRafraichir } from "@/lib/requetes";

type Visite = { id: number; eleve: number; eleve_nom: string; classe: string | null; le: string; motif: string; soins: string; suite: string; suite_libelle: string; parents_prevenus: boolean; par_nom: string };
const SUITES = [["classe", "Retour en classe"], ["repos", "Gardé au repos"], ["parents", "Remis aux parents"], ["evacue", "Évacué vers une structure de santé"]];

/** Cahier d'infirmerie : chaque passage est noté et les parents sont prévenus (sans le motif médical dans le message). */
export function Infirmerie() {
  const { peut } = useAuth();
  const rafraichir = useRafraichir();
  const [jour, setJour] = useState(aujourdhui());
  const [eleve, setEleve] = useState<EleveCourt | null>(null);
  const [f, setF] = useState({ motif: "", soins: "", suite: "classe", prevenir: true });
  const [envoi, setEnvoi] = useState(false);
  const { data } = useQuery({ queryKey: ["infirmerie", jour], queryFn: () => api<Visite[]>(`/api/infirmerie?jour=${jour}`) });

  async function noter(e: FormEvent) {
    e.preventDefault();
    if (!eleve) return;
    setEnvoi(true);
    try {
      const v = await post<Visite>("/api/infirmerie", { eleve: eleve.id, ...f });
      toast.success(v.parents_prevenus ? "Passage noté — parents prévenus" : "Passage noté");
      rafraichir("infirmerie");
      setEleve(null);
      setF({ motif: "", soins: "", suite: "classe", prevenir: true });
    } catch (err) { toast.error(messageErreur(err)); } finally { setEnvoi(false); }
  }

  return (
    <div className="space-y-6">
      <EnTete titre="Infirmerie" sousTitre="Cahier des passages : motif, soins donnés, suite. Ces informations sont chiffrées." />
      {peut("sante.gerer") ? (
        <Section titre="Nouveau passage">
          {eleve ? (
            <form onSubmit={noter} className="grid gap-4 rounded-xl border border-border/80 bg-card p-4 shadow-carte sm:grid-cols-2">
              <div className="flex items-center justify-between sm:col-span-2">
                <div className="font-semibold">{eleve.prenom} {eleve.nom} <span className="text-sm font-normal text-muted-foreground">· {eleve.classe ?? eleve.classe_nom ?? ""}</span></div>
                <Button type="button" size="icon" variant="ghost" aria-label="Changer d'élève" onClick={() => setEleve(null)}><X /></Button>
              </div>
              <Champ label="Motif"><Input required value={f.motif} onChange={(e) => setF({ ...f, motif: e.target.value })} placeholder="Maux de ventre, chute, fièvre…" /></Champ>
              <Champ label="Soins donnés"><Input value={f.soins} onChange={(e) => setF({ ...f, soins: e.target.value })} placeholder="Désinfection, repos, paracétamol…" /></Champ>
              <Champ label="Suite">
                <Choix value={f.suite} onChange={(e) => setF({ ...f, suite: e.target.value })}>{SUITES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Choix>
              </Champ>
              <label className="flex items-center gap-2 self-end pb-2 text-sm"><Switch checked={f.prevenir} onCheckedChange={(v) => setF({ ...f, prevenir: v })} /> Prévenir les parents</label>
              <div className="sm:col-span-2"><Button type="submit" disabled={envoi}><HeartPulse /> Noter le passage</Button></div>
            </form>
          ) : <ChoixEleve onChoix={setEleve} />}
        </Section>
      ) : null}
      <Section titre="Passages" action={<Input type="date" value={jour} max={aujourdhui()} onChange={(e) => setJour(e.target.value || aujourdhui())} className="h-9 w-auto" aria-label="Jour" />}>
        {data?.length ? (
          <Liste>
            {data.map((v) => (
              <div key={v.id} className="flex flex-wrap items-center gap-3 px-4 py-3 text-sm">
                <span className="chiffres w-12 text-muted-foreground">{heure(v.le)}</span>
                <div className="min-w-0 flex-1">
                  <div className="font-medium">{v.eleve_nom}{v.classe ? ` · ${v.classe}` : ""}</div>
                  <div className="text-xs text-muted-foreground">{v.motif}{v.soins ? ` — ${v.soins}` : ""} · {v.par_nom}{v.parents_prevenus ? " · parents prévenus" : ""}</div>
                </div>
                <Pastille ton={v.suite === "evacue" ? "rouge" : v.suite === "parents" ? "or" : v.suite === "repos" ? "bleu" : "vert"}>{v.suite_libelle}</Pastille>
              </div>
            ))}
          </Liste>
        ) : <p className="text-sm text-muted-foreground">Aucun passage ce jour-là.</p>}
      </Section>
    </div>
  );
}
