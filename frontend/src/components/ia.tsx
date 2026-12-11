import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Camera, Loader2, Send, Sparkles, TrendingUp } from "lucide-react";
import { toast } from "sonner";
import { Liste, Pastille, Section } from "@/components/design";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { api, envoyerFichier, messageErreur, patch, post } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fcfa } from "@/lib/format";

export type EtatIA = { configuree: boolean; active: boolean; disponible: boolean; quota_mensuel: number; consomme: number; modele: string };
export type AlerteDecrochage = { inscription: number; eleve_id: number; eleve: string; classe: string; score: number; raisons: string[]; niveau: "eleve" | "moyen" };
export type Tresorerie = { taux_recouvrement: number; retard: number; historique: { mois: string; encaisse: number }[]; prevision: { mois: string; du: number; prevu: number }[] };
export type LigneLue = { nom_lu: string; note: number | null; absent: boolean; lisible: boolean; inscription: number | null; eleve: string | null; confiance: number };

export const useEtatIA = () => useQuery({ queryKey: ["ia-etat"], queryFn: () => api<EtatIA>("/api/ia/etat"), staleTime: 60_000 });

const nomMois = (k: string) => {
  const [a, m] = k.split("-").map(Number);
  return new Date(a, m - 1, 1).toLocaleDateString("fr-FR", { month: "short" }).replace(".", "");
};

/** Élèves à risque : absences, retards, baisse des notes (calcul local, aucune IA nécessaire). */
export function CarteDecrochage() {
  const { data = [], isLoading } = useQuery({ queryKey: ["ia-decrochage"], queryFn: () => api<AlerteDecrochage[]>("/api/ia/decrochage") });
  if (isLoading || !data.length) return null;
  return (
    <Section titre={`Élèves à surveiller (${data.length})`}
      action={<span className="text-xs text-muted-foreground">absences, retards et notes des 30 derniers jours</span>}>
      <Liste>
        {data.slice(0, 6).map((a) => (
          <Link key={a.inscription} to={`/eleves/${a.eleve_id}`} className="flex items-start gap-3 px-4 py-3 hover:bg-muted/50">
            <span className={`mt-0.5 inline-flex size-9 shrink-0 items-center justify-center rounded-xl ${a.niveau === "eleve" ? "bg-rose-100 text-rose-700" : "bg-[#fdf3d8] text-[#7a5600]"}`}>
              <AlertTriangle className="size-4" />
            </span>
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2"><span className="truncate font-medium">{a.eleve}</span><span className="text-xs text-muted-foreground">{a.classe}</span></div>
              <div className="text-xs text-muted-foreground">{a.raisons.join(" · ")}</div>
            </div>
            <Pastille ton={a.niveau === "eleve" ? "rouge" : "or"}>{a.niveau === "eleve" ? "risque élevé" : "à suivre"}</Pastille>
          </Link>
        ))}
      </Liste>
    </Section>
  );
}

/** Encaissements passés et prévision des 3 prochains mois (taux de recouvrement observé). */
export function CarteTresorerie() {
  const { data } = useQuery({ queryKey: ["ia-tresorerie"], queryFn: () => api<Tresorerie>("/api/ia/tresorerie") });
  if (!data || (!data.historique.some((h) => h.encaisse) && !data.prevision.length)) return null;
  const barres = [...data.historique.map((h) => ({ mois: h.mois, v: h.encaisse, prevu: false })),
    ...data.prevision.slice(0, 3).map((p) => ({ mois: p.mois, v: p.prevu, prevu: true }))];
  const max = Math.max(1, ...barres.map((b) => b.v));
  const total3 = data.prevision.slice(0, 3).reduce((s, p) => s + p.prevu, 0);
  return (
    <Section titre="Trésorerie : encaissé et prévu"
      action={<span className="text-xs text-muted-foreground">recouvrement {Math.round(data.taux_recouvrement * 100)} %</span>}>
      <div className="rounded-2xl border bg-card p-4">
        <div className="flex h-36 items-end gap-2" role="img" aria-label="Encaissements mensuels et prévision">
          {barres.map((b) => (
            <div key={b.mois} className="flex flex-1 flex-col items-center gap-1" title={`${nomMois(b.mois)} : ${fcfa(b.v)}${b.prevu ? " (prévu)" : ""}`}>
              <div className={`w-full rounded-t-md ${b.prevu ? "border-2 border-dashed border-primary/60 bg-primary/10" : "bg-primary"}`}
                style={{ height: `${Math.max(4, (b.v / max) * 120)}px` }} />
              <span className={`text-[11px] ${b.prevu ? "font-medium text-primary" : "text-muted-foreground"}`}>{nomMois(b.mois)}</span>
            </div>
          ))}
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-1 text-sm">
          <span className="inline-flex items-center gap-1.5"><TrendingUp className="size-4 text-primary" /> Prévu sur 3 mois : <b className="chiffres">{fcfa(total3)}</b></span>
          {data.retard ? <span className="text-muted-foreground">dont rattrapage d'une partie des {fcfa(data.retard)} en retard</span> : null}
        </div>
      </div>
    </Section>
  );
}

/** Questions en langage naturel sur les chiffres anonymisés de l'école. */
export function CarteAssistant() {
  const { data: etat } = useEtatIA();
  const [question, setQuestion] = useState("");
  const [envoi, setEnvoi] = useState(false);
  const [reponse, setReponse] = useState<{ reponse: string; actions: string[] } | null>(null);
  if (!etat?.disponible) return null;

  async function demander(q = question) {
    if (q.trim().length < 4) return;
    setEnvoi(true);
    setQuestion(q);
    try {
      setReponse(await post<{ reponse: string; actions: string[] }>("/api/ia/assistant", { question: q }));
    } catch (e) {
      toast.error(messageErreur(e));
    } finally {
      setEnvoi(false);
    }
  }
  const exemples = ["Quelles classes ont le plus d'impayés ?", "Où sont les absences ce mois-ci ?", "Dans quelle matière la 3e A décroche-t-elle ?"];
  return (
    <Section titre="Assistant de direction">
      <div className="space-y-3 rounded-2xl border bg-gradient-to-br from-primary-soft/60 to-card p-4">
        <form onSubmit={(e) => { e.preventDefault(); demander(); }} className="flex gap-2">
          <div className="relative flex-1">
            <Sparkles className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-primary" />
            <Input value={question} onChange={(e) => setQuestion(e.target.value)} maxLength={500} className="pl-9"
              placeholder="Posez une question sur vos élèves, notes, absences ou finances…" aria-label="Question à l'assistant" />
          </div>
          <Button type="submit" disabled={envoi || question.trim().length < 4}>{envoi ? <Loader2 className="animate-spin" /> : <Send />}<span className="sr-only sm:not-sr-only">Demander</span></Button>
        </form>
        {!reponse && !envoi ? (
          <div className="flex flex-wrap gap-2">
            {exemples.map((x) => (
              <button key={x} onClick={() => demander(x)} className="rounded-full border bg-card px-3 py-1 text-xs text-muted-foreground hover:border-primary hover:text-foreground">{x}</button>
            ))}
          </div>
        ) : null}
        {reponse ? (
          <div className="space-y-2 rounded-xl bg-card p-3 text-sm">
            <p className="whitespace-pre-line leading-relaxed">{reponse.reponse}</p>
            {reponse.actions.length ? (
              <ul className="list-disc space-y-0.5 pl-5 text-muted-foreground">{reponse.actions.map((a) => <li key={a}>{a}</li>)}</ul>
            ) : null}
          </div>
        ) : null}
        <p className="text-[11px] text-muted-foreground">Seuls des chiffres agrégés sont envoyés : aucun nom d'élève ne quitte l'établissement.</p>
      </div>
    </Section>
  );
}

/** Réglage de l'IA pour l'école (direction). */
export function ReglagesIA() {
  const { peut } = useAuth();
  const client = useQueryClient();
  const { data } = useEtatIA();
  if (!data || !peut("utilisateurs.gerer")) return null;
  const part = data.quota_mensuel ? Math.min(100, Math.round((data.consomme / data.quota_mensuel) * 100)) : 0;

  async function basculer(active: boolean) {
    try {
      client.setQueryData(["ia-etat"], await patch<EtatIA>("/api/ia/etat", { active }));
      toast.success(active ? "IA activée" : "IA désactivée : les propositions se font par règles");
    } catch (e) {
      toast.error(messageErreur(e));
    }
  }
  return (
    <Section titre="Intelligence artificielle">
      <div className="space-y-4 rounded-2xl border bg-card p-5">
        <div className="flex items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-2 font-medium"><Sparkles className="size-4 text-primary" /> Appréciations, notes par photo, assistant</div>
            <p className="mt-1 text-sm text-muted-foreground">
              Les noms des élèves sont remplacés par des pseudonymes avant tout envoi. Désactivée, l'application propose des appréciations par règles.
            </p>
          </div>
          <Switch checked={data.active} onCheckedChange={basculer} disabled={!data.configuree} aria-label="Activer l'IA" />
        </div>
        {!data.configuree ? (
          <p className="rounded-lg bg-muted p-3 text-sm text-muted-foreground">Le serveur n'a pas de clé d'API IA : seules les fonctions sans IA sont disponibles.</p>
        ) : (
          <div>
            <div className="mb-1 flex justify-between text-xs text-muted-foreground">
              <span>Consommation du mois</span><span className="chiffres">{data.consomme.toLocaleString("fr-FR")} / {data.quota_mensuel.toLocaleString("fr-FR")} jetons</span>
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-muted"><div className={`h-full ${part > 85 ? "bg-rose-500" : "bg-primary"}`} style={{ width: `${part}%` }} /></div>
          </div>
        )}
      </div>
    </Section>
  );
}

/** Lecture d'une liste de notes photographiée : propositions à vérifier, jamais enregistrées d'office. */
export function NotesParPhoto({ evaluation, sur, ouvert, fermer, appliquer }: {
  evaluation: number; sur: number; ouvert: boolean; fermer: () => void;
  appliquer: (notes: Record<number, { valeur: string; absent: boolean }>) => void;
}) {
  const [envoi, setEnvoi] = useState(false);
  const [lignes, setLignes] = useState<LigneLue[] | null>(null);
  const [retenues, setRetenues] = useState<Record<number, boolean>>({});

  async function lire(f: File | undefined) {
    if (!f) return;
    setEnvoi(true);
    try {
      const r = await envoyerFichier<{ lignes: LigneLue[] }>("/api/ia/notes-photo", f, { evaluation: String(evaluation) });
      setLignes(r.lignes);
      setRetenues(Object.fromEntries(r.lignes.map((l, i) => [i, !!l.inscription && l.lisible])));
    } catch (e) {
      toast.error(messageErreur(e));
    } finally {
      setEnvoi(false);
    }
  }
  function valider() {
    const notes: Record<number, { valeur: string; absent: boolean }> = {};
    lignes?.forEach((l, i) => {
      if (retenues[i] && l.inscription) notes[l.inscription] = { valeur: l.absent || l.note == null ? "" : String(l.note).replace(".", ","), absent: l.absent };
    });
    appliquer(notes);
    toast.success(`${Object.keys(notes).length} note(s) reportée(s) : vérifiez puis enregistrez.`);
    setLignes(null);
    fermer();
  }
  return (
    <Dialog open={ouvert} onOpenChange={(o) => { if (!o) { setLignes(null); fermer(); } }}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>Saisir les notes par photo</DialogTitle>
          <DialogDescription>Photographiez la liste de notes (nom et note sur chaque ligne). Rien n'est enregistré avant votre vérification.</DialogDescription>
        </DialogHeader>
        {!lignes ? (
          <label className="flex cursor-pointer flex-col items-center gap-2 rounded-xl border-2 border-dashed p-8 text-center text-sm text-muted-foreground hover:border-primary">
            {envoi ? <Loader2 className="size-8 animate-spin text-primary" /> : <Camera className="size-8 text-primary" />}
            {envoi ? "Lecture de la photo…" : "Prendre ou choisir une photo (5 Mo au plus)"}
            <input type="file" accept="image/*" capture="environment" className="sr-only" disabled={envoi} onChange={(e) => lire(e.target.files?.[0])} />
          </label>
        ) : (
          <div className="max-h-[50vh] overflow-y-auto rounded-xl border">
            {lignes.map((l, i) => (
              <label key={i} className="flex items-center gap-3 border-b px-3 py-2 last:border-0">
                <input type="checkbox" checked={!!retenues[i]} disabled={!l.inscription}
                  onChange={(e) => setRetenues((r) => ({ ...r, [i]: e.target.checked }))} className="size-4 accent-[var(--primary)]" />
                <div className="min-w-0 flex-1">
                  <div className="truncate text-sm font-medium">{l.eleve ?? <span className="text-rose-600">Élève non reconnu</span>}</div>
                  <div className="truncate text-xs text-muted-foreground">lu : « {l.nom_lu} »</div>
                </div>
                {!l.lisible ? <Pastille ton="or">à vérifier</Pastille> : null}
                <span className="w-16 text-right font-semibold chiffres">{l.absent ? "abs." : l.note == null ? "—" : `${String(l.note).replace(".", ",")}/${sur}`}</span>
              </label>
            ))}
          </div>
        )}
        <DialogFooter>
          <Button variant="secondary" onClick={() => { setLignes(null); fermer(); }}>Annuler</Button>
          {lignes ? <Button onClick={valider} disabled={!Object.values(retenues).some(Boolean)}>Reporter dans la saisie</Button> : null}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
