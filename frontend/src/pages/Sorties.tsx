import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Ban, DoorOpen, KeyRound, PhoneCall, ScanLine, UserCheck, X } from "lucide-react";
import { toast } from "sonner";
import { Avatar, Champ, EnTete, Liste, Pastille, Section } from "@/components/design";
import { Scanner } from "@/components/Scanner";
import { AlerteSante, ChoixEleve, heure, type AlerteSanteT, type Personne } from "@/components/VieScolaire";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, messageErreur, post } from "@/lib/api";
import { useRafraichir } from "@/lib/requetes";

type Remise = { id: number; eleve: number; eleve_nom: string; classe: string | null; mode: string; mode_libelle: string; remis_a: string; lien: string; observation: string; par_nom: string; le: string };
type Fiche = {
  eleve: { id: number; prenom: string; nom: string; matricule: string; sexe: "F" | "M"; classe: string | null; photo: string | null; actif: boolean };
  sortie_autonome: boolean; alerte_sante: AlerteSanteT;
  responsables: { responsable: number; nom: string; lien: string; telephone: string; principal: boolean }[];
  interdits: { responsable: number; nom: string; lien: string }[];
  personnes: Personne[]; codes_en_attente: number; remises_du_jour: Remise[];
};
type Journal = { jour: string; remises: Remise[]; exceptions: number };

/** Portail, à la sortie : on ne remet l'enfant qu'à une personne autorisée, et les parents sont prévenus aussitôt. */
export function Sorties() {
  const rafraichir = useRafraichir();
  const [fiche, setFiche] = useState<Fiche | null>(null);
  const [scan, setScan] = useState(false);
  const [code, setCode] = useState("");
  const [exception, setException] = useState<{ remis_a: string; lien: string; observation: string } | null>(null);
  const [envoi, setEnvoi] = useState(false);
  const { data: journal } = useQuery({ queryKey: ["remises"], queryFn: () => api<Journal>("/api/sorties/remises"), refetchInterval: 30_000 });

  async function ouvrir(fn: () => Promise<Fiche>) {
    try { setFiche(await fn()); setCode(""); setException(null); setScan(false); } catch (e) { toast.error(messageErreur(e)); }
  }
  async function remettre(corps: Record<string, unknown>) {
    if (!fiche) return;
    setEnvoi(true);
    try {
      const r = await post<Remise>("/api/sorties/remises", { eleve: fiche.eleve.id, ...corps });
      toast.success(r.remis_a ? `${fiche.eleve.prenom} remis${fiche.eleve.sexe === "F" ? "e" : ""} à ${r.remis_a} — parents prévenus` : `Sortie de ${fiche.eleve.prenom} enregistrée — parents prévenus`);
      rafraichir("remises");
      setFiche(null);
    } catch (e) { toast.error(messageErreur(e), { duration: 8000 }); } finally { setEnvoi(false); }
  }

  return (
    <div className="space-y-6">
      <EnTete titre="Sorties" sousTitre="Cherchez l'élève ou scannez sa carte : la liste des personnes autorisées s'affiche avec leur photo." />
      {fiche ? (
        <div className="space-y-4 rounded-2xl border border-border/80 bg-card p-4 shadow-carte md:p-5">
          <div className="flex items-start gap-4">
            {fiche.eleve.photo ? <img src={fiche.eleve.photo} alt="" className="h-24 w-20 rounded-xl object-cover" /> : <Avatar prenom={fiche.eleve.prenom} nom={fiche.eleve.nom} taille="lg" />}
            <div className="min-w-0 flex-1 space-y-1.5">
              <div className="text-xl font-semibold leading-tight">{fiche.eleve.prenom} {fiche.eleve.nom}</div>
              <div className="text-sm text-muted-foreground">{fiche.eleve.classe ?? "non inscrit"} · {fiche.eleve.matricule}</div>
              {fiche.remises_du_jour.length ? <Pastille ton="or">Déjà sorti{fiche.eleve.sexe === "F" ? "e" : ""} à {heure(fiche.remises_du_jour[0].le)} avec {fiche.remises_du_jour[0].remis_a || "personne (sortie autonome)"}</Pastille> : null}
            </div>
            <Button size="icon" variant="ghost" aria-label="Fermer" onClick={() => setFiche(null)}><X /></Button>
          </div>
          <AlerteSante alerte={fiche.alerte_sante} />
          {fiche.interdits.map((i) => (
            <div key={i.responsable} role="alert" className="flex items-center gap-2 rounded-xl bg-[#b42323] px-3 py-2.5 text-sm font-semibold text-white">
              <Ban className="size-5 shrink-0" /> NE PAS REMETTRE à {i.nom} ({i.lien.toLowerCase()}) — prévenez la direction.
            </div>
          ))}
          <div>
            <h2 className="mb-2 text-sm font-semibold text-muted-foreground">Remettre à</h2>
            <div className="grid gap-2 sm:grid-cols-2">
              {fiche.responsables.map((r) => (
                <button key={`r${r.responsable}`} type="button" disabled={envoi} onClick={() => remettre({ mode: "responsable", responsable: r.responsable })}
                  className="flex items-center gap-3 rounded-xl border p-3 text-left transition-colors hover:border-primary hover:bg-primary/5">
                  <Avatar prenom={r.nom} nom="" />
                  <span className="min-w-0 flex-1"><span className="block truncate font-medium">{r.nom}</span><span className="text-xs text-muted-foreground">{r.lien}{r.telephone ? ` · ${r.telephone}` : ""}</span></span>
                  <UserCheck className="size-5 text-primary" />
                </button>
              ))}
              {fiche.personnes.map((p) => (
                <button key={`p${p.id}`} type="button" disabled={envoi} onClick={() => remettre({ mode: "personne", personne: p.id })}
                  className="flex items-center gap-3 rounded-xl border p-3 text-left transition-colors hover:border-primary hover:bg-primary/5">
                  {p.photo ? <img src={p.photo} alt="" className="size-14 rounded-lg object-cover" /> : <Avatar prenom={p.nom} nom="" />}
                  <span className="min-w-0 flex-1"><span className="block truncate font-medium">{p.nom}</span><span className="text-xs text-muted-foreground">{[p.lien, p.piece ? `pièce ${p.piece}` : ""].filter(Boolean).join(" · ") || "Personne autorisée"}</span></span>
                  <UserCheck className="size-5 text-primary" />
                </button>
              ))}
            </div>
            {!fiche.responsables.length && !fiche.personnes.length ? <p className="text-sm text-muted-foreground">Aucune personne autorisée n'est enregistrée pour cet élève.</p> : null}
          </div>
          <div className="grid gap-3 border-t pt-4 md:grid-cols-2">
            <form onSubmit={(e) => { e.preventDefault(); remettre({ mode: "code", code }); }} className="space-y-2">
              <Champ label={`Code donné par le parent${fiche.codes_en_attente ? ` (${fiche.codes_en_attente} en attente aujourd'hui)` : ""}`}>
                <div className="flex gap-2">
                  <Input value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))} inputMode="numeric" placeholder="6 chiffres" className="chiffres text-lg tracking-[0.3em]" />
                  <Button type="submit" disabled={envoi || code.length !== 6}><KeyRound /> Vérifier</Button>
                </div>
              </Champ>
            </form>
            <div className="flex flex-wrap items-end gap-2">
              {fiche.sortie_autonome ? <Button variant="secondary" disabled={envoi} onClick={() => remettre({ mode: "seul" })}><DoorOpen /> Sortie autonome</Button> : null}
              <Button variant="ghost" onClick={() => setException(exception ? null : { remis_a: "", lien: "", observation: "" })}><PhoneCall /> Autre personne (accord par téléphone)</Button>
            </div>
          </div>
          {exception ? (
            <form onSubmit={(e) => { e.preventDefault(); remettre({ mode: "exception", ...exception }); }} className="grid gap-3 rounded-xl bg-or-soft p-3 sm:grid-cols-2">
              <p className="text-sm text-[#5c4100] sm:col-span-2">Sortie exceptionnelle : appelez d'abord un parent au numéro de la fiche. Elle est inscrite au journal de sécurité et les parents reçoivent une alerte.</p>
              <Champ label="Remis à"><Input required value={exception.remis_a} onChange={(e) => setException({ ...exception, remis_a: e.target.value })} /></Champ>
              <Champ label="Lien"><Input value={exception.lien} onChange={(e) => setException({ ...exception, lien: e.target.value })} placeholder="Voisin, cousin…" /></Champ>
              <Champ label="Qui a donné son accord, et quand ?" className="sm:col-span-2"><Input required minLength={5} value={exception.observation} onChange={(e) => setException({ ...exception, observation: e.target.value })} placeholder="ex. La mère, jointe au 77… à 16 h 50" /></Champ>
              <div className="sm:col-span-2"><Button type="submit" disabled={envoi}>Enregistrer la sortie exceptionnelle</Button></div>
            </form>
          ) : null}
        </div>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          <ChoixEleve source="/api/sorties/recherche" onChoix={(e) => ouvrir(() => api<Fiche>(`/api/sorties/eleves/${e.id}`))} />
          <div className="space-y-2">
            {scan ? <Scanner onLecture={(qr) => ouvrir(() => post<Fiche>("/api/sorties/lire", { qr }))} />
              : <Button variant="secondary" className="w-full" onClick={() => setScan(true)}><ScanLine /> Scanner la carte de l'élève</Button>}
          </div>
        </div>
      )}
      <Section titre="Sorties du jour" action={journal ? <span className="text-sm text-muted-foreground">{journal.remises.length} sortie(s){journal.exceptions ? ` · ${journal.exceptions} exceptionnelle(s)` : ""}</span> : undefined}>
        {journal?.remises.length ? (
          <Liste>
            {journal.remises.map((r) => (
              <div key={r.id} className="flex flex-wrap items-center gap-3 px-4 py-2.5 text-sm">
                <span className="chiffres w-12 text-muted-foreground">{heure(r.le)}</span>
                <div className="min-w-0 flex-1">
                  <div className="truncate font-medium">{r.eleve_nom}{r.classe ? ` · ${r.classe}` : ""}</div>
                  <div className="truncate text-xs text-muted-foreground">{r.remis_a ? `remis à ${r.remis_a}${r.lien ? ` (${r.lien.toLowerCase()})` : ""}` : "sortie autonome"} · par {r.par_nom}{r.observation ? ` · ${r.observation}` : ""}</div>
                </div>
                <Pastille ton={r.mode === "exception" ? "rouge" : r.mode === "code" ? "bleu" : "vert"}>{r.mode_libelle}</Pastille>
              </div>
            ))}
          </Liste>
        ) : <p className="text-sm text-muted-foreground">Aucune sortie enregistrée aujourd'hui.</p>}
      </Section>
    </div>
  );
}
