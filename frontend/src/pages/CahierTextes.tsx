import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { BookOpenText, Check, NotebookPen, Pencil, Plus, Trash2, TriangleAlert } from "lucide-react";
import { toast } from "sonner";
import { Champ, Choix, EnTete, Liste, Pastille, Section, Squelette } from "@/components/design";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { api, messageErreur, patch, post, supprimer } from "@/lib/api";
import { aujourdhui, date } from "@/lib/format";
import { useRafraichir } from "@/lib/requetes";

type Cours = { id: number; matiere: string; classe: string; classe_id: number; enseignant: string };
type Seance = {
  id: number; cours: number; matiere: string; classe: string; date: string; contenu: string; devoirs: string; pour_le: string | null;
  par: string; vise: boolean; vise_par: string; modifiable: boolean;
};
type Cahier = { cours: Cours[]; seances: Seance[]; en_retard: { cours: number; matiere: string; classe: string; enseignant: string }[]; peut_viser: boolean };
type Fiche = { id?: number; cours: string; date: string; contenu: string; devoirs: string; pour_le: string };

const ZONE = "min-h-24 w-full rounded-lg border border-input bg-card px-3 py-2 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/50";

/** Cahier de textes : la leçon du jour et le travail à faire, visibles des parents ; la direction suit et vise. */
export function CahierTextes() {
  // L'accueil de l'enseignant envoie ici avec ?cours=… (et &nouvelle=1 pour signer la séance du jour).
  const [params, setParams] = useSearchParams();
  const [filtre, setFiltre] = useState(params.get("cours") ?? "");
  const { data } = useQuery({ queryKey: ["cahier", filtre], queryFn: () => api<Cahier>(`/api/cahier-de-textes${filtre ? `?cours=${filtre}` : ""}`) });
  const rafraichir = useRafraichir();
  const [fiche, setFiche] = useState<Fiche | null>(null);
  const [occupe, setOccupe] = useState(false);

  // Ouvre la fiche « nouvelle séance » une seule fois, puis retire le paramètre de l'adresse.
  useEffect(() => {
    if (!data || params.get("nouvelle") !== "1") return;
    const cours = params.get("cours");
    if (cours && data.cours.some((c) => String(c.id) === cours)) setFiche({ cours, date: aujourdhui(), contenu: "", devoirs: "", pour_le: "" });
    setParams(cours ? { cours } : {}, { replace: true });
  }, [data, params, setParams]);

  async function enregistrer(e: FormEvent) {
    e.preventDefault();
    if (!fiche) return;
    setOccupe(true);
    try {
      const corps = { cours: Number(fiche.cours), date: fiche.date, contenu: fiche.contenu, devoirs: fiche.devoirs, pour_le: fiche.pour_le || null };
      if (fiche.id) await patch(`/api/cahier-de-textes/${fiche.id}`, corps);
      else await post("/api/cahier-de-textes", corps);
      toast.success("Cahier de textes mis à jour. Les parents voient le travail à faire.");
      setFiche(null);
      rafraichir("cahier");
    } catch (err) { toast.error(messageErreur(err)); } finally { setOccupe(false); }
  }
  async function agir(fn: () => Promise<unknown>, message: string) {
    try { await fn(); toast.success(message); rafraichir("cahier"); } catch (err) { toast.error(messageErreur(err)); }
  }

  if (!data) return <Squelette lignes={5} />;
  const nouvelle = () => setFiche({ cours: filtre || String(data.cours[0]?.id ?? ""), date: aujourdhui(), contenu: "", devoirs: "", pour_le: "" });
  return (
    <div className="space-y-6">
      <EnTete titre="Cahier de textes" sousTitre="Ce qui a été fait en classe et le travail à faire. Les familles le lisent depuis leur espace."
        actions={data.cours.length ? <Button onClick={nouvelle}><Plus /> Nouvelle séance</Button> : undefined} />
      {data.peut_viser && data.en_retard.length ? (
        <div className="space-y-2 rounded-xl border border-or/40 bg-or-soft/60 p-4">
          <p className="flex items-center gap-2 text-sm font-semibold"><TriangleAlert className="size-4" /> {data.en_retard.length} cahier(s) sans séance depuis dix jours</p>
          <p className="text-sm text-muted-foreground">{data.en_retard.slice(0, 8).map((c) => `${c.matiere} ${c.classe} (${c.enseignant})`).join(" · ")}{data.en_retard.length > 8 ? " …" : ""}</p>
        </div>
      ) : null}
      {data.cours.length > 1 ? (
        <Choix value={filtre} onChange={(e) => setFiltre(e.target.value)} className="max-w-sm" aria-label="Cours">
          <option value="">Tous les cours</option>
          {data.cours.map((c) => <option key={c.id} value={c.id}>{c.matiere} · {c.classe}{c.enseignant ? ` · ${c.enseignant}` : ""}</option>)}
        </Choix>
      ) : null}
      {!data.cours.length ? <EmptyState icon={NotebookPen} title="Aucun cours à votre nom" description="Le cahier de textes se remplit pour les cours dont vous êtes l'enseignant." />
        : !data.seances.length ? <EmptyState icon={BookOpenText} title="Cahier encore vide" description="Notez la première séance : la leçon, puis le travail à faire s'il y en a." />
        : (
          <Section titre="Séances">
            <Liste>
              {data.seances.map((s) => (
                <div key={s.id} className="space-y-1.5 p-4">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold">{s.matiere} · {s.classe}</span>
                    <span className="text-sm text-muted-foreground">{date(s.date)} · {s.par}</span>
                    {s.vise ? <Pastille ton="vert">Visé par {s.vise_par}</Pastille> : null}
                    <span className="ml-auto flex gap-1">
                      {data.peut_viser ? (
                        <Button size="sm" variant={s.vise ? "ghost" : "secondary"} onClick={() => agir(() => patch(`/api/cahier-de-textes/${s.id}`, { viser: !s.vise }), s.vise ? "Visa retiré." : "Séance visée.")}>
                          <Check /> {s.vise ? "Retirer le visa" : "Viser"}
                        </Button>
                      ) : null}
                      {s.modifiable ? (
                        <>
                          <Button size="icon" variant="ghost" aria-label="Modifier" onClick={() => setFiche({ id: s.id, cours: String(s.cours), date: s.date, contenu: s.contenu, devoirs: s.devoirs, pour_le: s.pour_le ?? "" })}><Pencil /></Button>
                          <Button size="icon" variant="ghost" aria-label="Supprimer" onClick={() => confirm("Supprimer cette séance du cahier ?") && agir(() => supprimer(`/api/cahier-de-textes/${s.id}`), "Séance supprimée.")}><Trash2 /></Button>
                        </>
                      ) : null}
                    </span>
                  </div>
                  <p className="whitespace-pre-line text-sm">{s.contenu}</p>
                  {s.devoirs ? (
                    <p className="whitespace-pre-line rounded-lg bg-muted/60 px-3 py-2 text-sm">
                      <span className="font-semibold">À faire{s.pour_le ? ` pour le ${date(s.pour_le)}` : ""} : </span>{s.devoirs}
                    </p>
                  ) : null}
                </div>
              ))}
            </Liste>
          </Section>
        )}

      <Dialog open={fiche !== null} onOpenChange={(o) => !o && setFiche(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{fiche?.id ? "Modifier la séance" : "Nouvelle séance"}</DialogTitle>
            <DialogDescription>Une fois visée par la direction des études, la séance ne se modifie plus.</DialogDescription>
          </DialogHeader>
          {fiche ? (
            <form onSubmit={enregistrer} className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-[1fr_auto]">
                <Champ label="Cours">
                  <Choix required disabled={!!fiche.id} value={fiche.cours} onChange={(e) => setFiche({ ...fiche, cours: e.target.value })}>
                    {data.cours.map((c) => <option key={c.id} value={c.id}>{c.matiere} · {c.classe}</option>)}
                  </Choix>
                </Champ>
                <Champ label="Date"><Input type="date" required max={aujourdhui()} disabled={!!fiche.id} value={fiche.date} onChange={(e) => setFiche({ ...fiche, date: e.target.value })} /></Champ>
              </div>
              <Champ label="Ce qui a été fait en classe"><textarea required className={ZONE} value={fiche.contenu} onChange={(e) => setFiche({ ...fiche, contenu: e.target.value })} /></Champ>
              <Champ label="Travail à faire" aide="Facultatif. Les parents le voient tout de suite."><textarea className={ZONE} value={fiche.devoirs} onChange={(e) => setFiche({ ...fiche, devoirs: e.target.value })} /></Champ>
              {fiche.devoirs.trim() ? <Champ label="À rendre pour le"><Input type="date" min={fiche.date} value={fiche.pour_le} onChange={(e) => setFiche({ ...fiche, pour_le: e.target.value })} /></Champ> : null}
              <DialogFooter><Button type="button" variant="secondary" onClick={() => setFiche(null)}>Annuler</Button><Button type="submit" disabled={occupe}>Enregistrer</Button></DialogFooter>
            </form>
          ) : null}
        </DialogContent>
      </Dialog>
    </div>
  );
}
