import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Lock, PenLine, Sparkles, Wand2 } from "lucide-react";
import { toast } from "sonner";
import { Choix, EnTete, Pastille } from "@/components/design";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Textarea } from "@/components/ui/textarea";
import { api, messageErreur, post, remplacer } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { note, periodeCourante, rang, useAnneeActive, useClasses, usePeriodes } from "@/lib/requetes";
import type { EtatIA } from "@/components/ia";

type Ligne = { inscription: number; eleve: string; moyenne: number | null; rang: number | null; absences: number; texte: string; source: "manuelle" | "regles" | "ia" | null };
type Donnees = { verrouille: boolean; bareme: number; ia: EtatIA; eleves: Ligne[] };

const SOURCES = { manuelle: ["relue", "vert"], regles: ["proposée", "bleu"], ia: ["proposée par l'IA", "or"] } as const;

export function Appreciations() {
  const { peut } = useAuth();
  const client = useQueryClient();
  const { annee } = useAnneeActive();
  const { data: classes = [] } = useClasses(annee?.id);
  const { data: periodes } = usePeriodes(annee?.id);
  const [classe, setClasse] = useState<number | null>(null);
  const [periode, setPeriode] = useState<number | null>(null);
  const [envoi, setEnvoi] = useState(false);
  useEffect(() => { if (!classe && classes.length) setClasse(classes[0].id); }, [classes, classe]);
  useEffect(() => { if (!periode && periodes?.length) setPeriode(periodeCourante(periodes)!.id); }, [periodes, periode]);

  const cle = ["appreciations", classe, periode];
  const { data: d } = useQuery({ queryKey: cle, enabled: !!classe && !!periode,
    queryFn: () => api<Donnees>(`/api/ia/appreciations?classe=${classe}&periode=${periode}`) });
  const modifiable = !!d && !d.verrouille && peut("notes.valider");

  async function proposer(ia: boolean) {
    const ecraser = d?.eleves.some((e) => e.source === "manuelle")
      ? confirm("Certaines appréciations ont été relues à la main. Les remplacer aussi ?\n\nOK : tout remplacer · Annuler : les garder")
      : false;
    setEnvoi(true);
    try {
      const r = await post<{ proposees: number; source: string; conservees: number }>("/api/ia/appreciations", { classe, periode, ia, ecraser });
      toast.success(`${r.proposees} appréciation(s) proposée(s)${r.source === "regles" && ia ? " par règles (IA indisponible)" : ""}${r.conservees ? `, ${r.conservees} relue(s) conservée(s)` : ""}. Relisez-les avant le conseil.`);
      client.invalidateQueries({ queryKey: cle });
    } catch (e) {
      toast.error(messageErreur(e));
    } finally {
      setEnvoi(false);
    }
  }

  async function enregistrer(l: Ligne, texte: string) {
    if (texte.trim() === l.texte) return;
    try {
      const r = await remplacer<{ texte: string; source: Ligne["source"] }>("/api/ia/appreciations", { inscription: l.inscription, periode, texte });
      client.setQueryData<Donnees>(cle, (x) => x && { ...x, eleves: x.eleves.map((e) => (e.inscription === l.inscription ? { ...e, ...r } : e)) });
    } catch (e) {
      toast.error(messageErreur(e));
    }
  }

  const relues = d?.eleves.filter((e) => e.source === "manuelle").length ?? 0;
  return (
    <div className="space-y-5">
      <Link to="/resultats" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"><ArrowLeft className="size-4" /> Résultats</Link>
      <EnTete titre="Appréciations du bulletin" sousTitre="Proposées à partir des résultats, relues et corrigées par l'équipe, puis signées au conseil de classe."
        actions={<>
          <Choix value={classe ?? ""} onChange={(e) => setClasse(Number(e.target.value))} className="w-36" aria-label="Classe">
            {classes.map((c) => <option key={c.id} value={c.id}>{c.nom}</option>)}
          </Choix>
          <Choix value={periode ?? ""} onChange={(e) => setPeriode(Number(e.target.value))} className="w-40" aria-label="Période">
            {periodes?.map((p) => <option key={p.id} value={p.id}>{p.nom}</option>)}
          </Choix>
        </>} />

      {d?.verrouille ? (
        <p className="flex items-center gap-2 rounded-lg bg-muted p-3 text-sm text-muted-foreground"><Lock className="size-4" /> Conseil tenu : les appréciations figurent sur les bulletins signés.</p>
      ) : null}

      {modifiable ? (
        <div className="flex flex-col gap-3 rounded-2xl border bg-card p-4 sm:flex-row sm:items-center">
          <div className="flex-1 text-sm">
            <div className="font-medium">Gagnez du temps avant le conseil</div>
            <div className="text-muted-foreground">
              {d.ia.disponible ? "L'IA rédige à partir de pseudonymes (E1, E2…) : aucun nom n'est transmis." : "Propositions par règles (moyenne, progression, absences)."}
              {" "}{relues}/{d.eleves.length} relue(s).
            </div>
          </div>
          <Button variant="secondary" onClick={() => proposer(false)} disabled={envoi}><Wand2 /> Proposer (règles)</Button>
          {d.ia.disponible ? <Button onClick={() => proposer(true)} disabled={envoi}><Sparkles /> Proposer avec l'IA</Button> : null}
        </div>
      ) : null}

      {d && !d.eleves.length ? <EmptyState icon={PenLine} title="Aucun élève" description="Aucun résultat pour cette classe et cette période." /> : null}

      <div className="space-y-3">
        {d?.eleves.map((l) => (
          <div key={`${l.inscription}-${periode}`} className="rounded-2xl border bg-card p-4">
            <div className="mb-2 flex flex-wrap items-center gap-x-3 gap-y-1">
              <span className="font-medium">{l.eleve}</span>
              <span className="text-sm text-muted-foreground chiffres">{note(l.moyenne)}/{d.bareme} · {rang(l.rang)} · {l.absences} abs.</span>
              <span className="flex-1" />
              {l.source ? <Pastille ton={SOURCES[l.source][1]}>{SOURCES[l.source][0]}</Pastille> : null}
            </div>
            <Textarea defaultValue={l.texte} key={l.texte} maxLength={400} rows={2} disabled={!modifiable}
              placeholder={modifiable ? "Appréciation du conseil de classe…" : "—"} aria-label={`Appréciation de ${l.eleve}`}
              onBlur={(e) => enregistrer(l, e.target.value)} />
          </div>
        ))}
      </div>
    </div>
  );
}
