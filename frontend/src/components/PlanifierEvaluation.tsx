import { useEffect, useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CalendarCheck, CircleX, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { Champ, Choix } from "@/components/design";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { api, messageErreur, post } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { aujourdhui, date } from "@/lib/format";
import { periodeCourante } from "@/lib/requetes";
import type { Cours, Evaluation, Periode } from "@/lib/types";

type Suggestion = { date: string; heure_debut: string; heure_fin: string; salle: string; periode: number | null; alertes: string[] };
type Verif = { bloquants: string[]; alertes: string[] };

/**
 * Planifier un devoir ou une composition : créneaux proposés depuis l'emploi du temps, contrôle des conflits en direct
 * (deux évaluations au même moment, trop d'évaluations le même jour, dimanche, jour férié…).
 */
export function PlanifierEvaluation({ ouvert, fermer, cours, periodes, choixCours, apres }: {
  ouvert: boolean;
  fermer: () => void;
  cours: Cours | null;
  periodes: Periode[] | undefined;
  /** Liste de cours à proposer quand aucun n'est imposé (calendrier). */
  choixCours?: Cours[];
  apres?: (ev: Evaluation) => void;
}) {
  const { peut } = useAuth();
  const vide = { cours: "", titre: "", type: "devoir", date: aujourdhui(), heure_debut: "", heure_fin: "", salle: "", programme: "", sur: "20" };
  const [f, setF] = useState(vide);
  const [forcer, setForcer] = useState(false);
  const [envoi, setEnvoi] = useState(false);
  const coursId = cours?.id ?? (Number(f.cours) || null);
  const coursChoisi = cours ?? choixCours?.find((c) => c.id === coursId) ?? null;
  const periode = periodes?.find((p) => p.debut <= f.date && f.date <= p.fin) ?? periodeCourante(periodes);

  useEffect(() => { if (ouvert) { setF({ ...vide, cours: cours ? String(cours.id) : "" }); setForcer(false); } }, [ouvert]); // eslint-disable-line react-hooks/exhaustive-deps

  const { data: suggestions } = useQuery({
    queryKey: ["suggestions-eval", coursId],
    enabled: ouvert && !!coursId,
    queryFn: () => api<Suggestion[]>(`/api/evaluations/suggestions?cours=${coursId}`),
  });

  const [verif, setVerif] = useState<Verif | null>(null);
  useEffect(() => {
    if (!ouvert || !coursId || !f.date) return setVerif(null);
    const t = setTimeout(() => {
      post<Verif>("/api/evaluations/verifier", { cours: coursId, date: f.date, type: f.type, periode: periode?.id,
        heure_debut: f.heure_debut || null, heure_fin: f.heure_fin || null }).then(setVerif).catch(() => setVerif(null));
    }, 350);
    return () => clearTimeout(t);
  }, [ouvert, coursId, f.date, f.heure_debut, f.heure_fin, f.type, periode?.id]);

  async function valider(e: FormEvent) {
    e.preventDefault();
    if (!coursId || !periode) return toast.error(!coursId ? "Choisissez le cours." : "Aucune période ne contient cette date.");
    setEnvoi(true);
    try {
      const ev = await post<Evaluation>("/api/evaluations", {
        cours: coursId, periode: periode.id, titre: f.titre, type: f.type, date: f.date, sur: Number(f.sur),
        heure_debut: f.heure_debut || null, heure_fin: f.heure_fin || null, salle: f.salle, programme: f.programme, forcer });
      toast.success(f.date > aujourdhui() ? "Évaluation planifiée : elle apparaît dans l'espace des familles." : "Évaluation créée");
      fermer();
      apres?.(ev);
    } catch (err) {
      toast.error(messageErreur(err));
    } finally {
      setEnvoi(false);
    }
  }

  const champ = (k: keyof typeof f) => ({ value: f[k], onChange: (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value }) });
  const bloque = !!verif?.bloquants.length && !forcer;

  return (
    <Dialog open={ouvert} onOpenChange={(o) => !o && fermer()}>
      <DialogContent className="max-h-[94dvh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>Planifier une évaluation</DialogTitle>
          <DialogDescription>{coursChoisi ? `${coursChoisi.matiere_nom} · ${coursChoisi.classe_nom}` : "Choisissez la classe et la matière."}</DialogDescription>
        </DialogHeader>
        <form onSubmit={valider} className="grid gap-4 sm:grid-cols-2">
          {!cours && choixCours ? (
            <Champ label="Cours" className="sm:col-span-2">
              <Choix required {...champ("cours")}>
                <option value="">Choisir…</option>
                {choixCours.map((c) => <option key={c.id} value={c.id}>{c.classe_nom} — {c.matiere_nom}</option>)}
              </Choix>
            </Champ>
          ) : null}

          {suggestions?.length ? (
            <div className="sm:col-span-2">
              <div className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-muted-foreground"><Sparkles className="size-3.5" /> Prochaines séances libres (emploi du temps)</div>
              <div className="flex flex-wrap gap-1.5">
                {suggestions.map((s) => {
                  const actif = f.date === s.date && f.heure_debut === s.heure_debut;
                  return (
                    <button type="button" key={s.date + s.heure_debut} onClick={() => setF({ ...f, date: s.date, heure_debut: s.heure_debut, heure_fin: s.heure_fin, salle: s.salle || f.salle })}
                      className={"rounded-full border px-3 py-1 text-xs transition-colors " + (actif ? "border-primary bg-primary text-primary-foreground" : "hover:border-primary")}>
                      {date(s.date, { weekday: "short", day: "numeric", month: "short" })} · {s.heure_debut}–{s.heure_fin}{s.alertes.length ? " ⚠" : ""}
                    </button>
                  );
                })}
              </div>
            </div>
          ) : suggestions && coursId ? (
            <p className="text-xs text-muted-foreground sm:col-span-2">Aucune séance libre de cette matière dans les 5 prochaines semaines (emploi du temps, jours fériés, évaluations déjà prévues) : choisissez la date librement.</p>
          ) : null}

          <Champ label="Titre" className="sm:col-span-2"><Input required {...champ("titre")} placeholder="ex. Devoir n° 2" /></Champ>
          <Champ label="Type">
            <Choix {...champ("type")}><option value="devoir">Devoir / interrogation</option><option value="composition">Composition</option></Choix>
          </Champ>
          <Champ label="Noté sur"><Input type="number" min={1} max={100} {...champ("sur")} /></Champ>
          <Champ label="Date" aide={periode ? periode.nom : undefined}><Input type="date" required {...champ("date")} /></Champ>
          <div className="grid grid-cols-2 gap-2">
            <Champ label="Début"><Input type="time" {...champ("heure_debut")} /></Champ>
            <Champ label="Fin"><Input type="time" {...champ("heure_fin")} /></Champ>
          </div>
          <Champ label="Salle"><Input {...champ("salle")} placeholder="facultatif" /></Champ>
          <Champ label="À réviser" aide="Visible par les élèves et les familles"><Input {...champ("programme")} placeholder="ex. Chapitre 3 : fractions" /></Champ>

          {verif && (verif.bloquants.length || verif.alertes.length) ? (
            <div className="space-y-1.5 sm:col-span-2">
              {verif.bloquants.map((m) => <p key={m} className="flex gap-2 rounded-lg bg-[#fbe6e6] px-3 py-2 text-sm text-[#a32b2b]"><CircleX className="mt-0.5 size-4 shrink-0" />{m}</p>)}
              {verif.alertes.map((m) => <p key={m} className="flex gap-2 rounded-lg bg-or-soft px-3 py-2 text-sm text-[#7a5600]"><AlertTriangle className="mt-0.5 size-4 shrink-0" />{m}</p>)}
              {verif.bloquants.length && peut("notes.valider") ? (
                <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={forcer} onChange={(e) => setForcer(e.target.checked)} /> Passer outre (décision de la direction)</label>
              ) : null}
            </div>
          ) : verif ? <p className="flex items-center gap-2 text-sm text-emerald-700 sm:col-span-2"><CalendarCheck className="size-4" /> Aucun conflit.</p> : null}

          <DialogFooter className="sm:col-span-2">
            <Button type="button" variant="secondary" onClick={fermer}>Annuler</Button>
            <Button type="submit" disabled={envoi || bloque}>{f.date > aujourdhui() ? "Planifier" : "Créer et saisir les notes"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
