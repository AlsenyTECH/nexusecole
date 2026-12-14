import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Award, HeartPulse, Search, ShieldAlert, TriangleAlert, UserPlus } from "lucide-react";
import { toast } from "sonner";
import { Avatar, Champ, Choix, Liste, Pastille, Section } from "@/components/design";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { api, messageErreur, patch, post, remplacer, supprimer, type Page } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { aujourdhui, date } from "@/lib/format";
import { reduirePhoto } from "@/lib/photo";
import { useRafraichir } from "@/lib/requetes";
import { cn } from "@/lib/utils";
import type { Eleve } from "@/lib/types";

export type AlerteSanteT = { niveau: "surveiller" | "vital"; texte: string } | null;
export type Personne = {
  id: number; nom: string; lien: string; telephone?: string; piece?: string; valable_jusqu: string | null;
  active: boolean; valable: boolean; photo: string | null;
};
export type Fait = {
  id: number; eleve: number; eleve_nom: string; classe: string; nature: "incident" | "merite"; categorie: string;
  categorie_libelle: string; gravite: number; points: number; description: string; sanction: string; sanction_libelle: string;
  date: string; parents_informes: boolean; par: number; par_nom: string;
};
export type Discipline = {
  faits: Fait[]; points: number; incidents: number; merites: number;
  catalogue: { incidents: Record<string, string>; merites: Record<string, string>; sanctions: Record<string, string> };
};
export type EleveCourt = { id: number; prenom: string; nom: string; matricule: string; classe?: string | null; classe_nom?: string | null };

/** Consigne médicale courte : la seule information de santé montrée hors du dossier. */
export function AlerteSante({ alerte, className }: { alerte: AlerteSanteT | undefined; className?: string }) {
  if (!alerte) return null;
  const vital = alerte.niveau === "vital";
  return (
    <div role="alert" className={cn("flex items-start gap-2 rounded-xl px-3 py-2 text-sm font-medium",
      vital ? "bg-[#fbe6e6] text-[#8f1f1f]" : "bg-or-soft text-[#5c4100]", className)}>
      <HeartPulse className="mt-0.5 size-4 shrink-0" />
      <span><b>{vital ? "Risque vital" : "Santé"} :</b> {alerte.texte}</span>
    </div>
  );
}

/** Recherche d'un élève par son nom (au moins 2 lettres). `source` : adresse de recherche, « ?q= » est ajouté. */
export function ChoixEleve({ source = "/api/eleves", onChoix, placeholder = "Nom, prénom ou matricule de l'élève" }: {
  source?: string; onChoix: (e: EleveCourt) => void; placeholder?: string;
}) {
  const [q, setQ] = useState("");
  const [terme, setTerme] = useState("");
  useEffect(() => { const t = setTimeout(() => setTerme(q.trim()), 250); return () => clearTimeout(t); }, [q]);
  const { data } = useQuery({
    queryKey: ["choix-eleve", source, terme], enabled: terme.length >= 2,
    queryFn: async () => {
      const r = await api<EleveCourt[] | Page<EleveCourt>>(`${source}?q=${encodeURIComponent(terme)}`);
      return Array.isArray(r) ? r : r.results.slice(0, 12);
    },
  });
  return (
    <div className="space-y-2">
      <div className="relative">
        <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
        <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={placeholder} className="pl-9" aria-label="Chercher un élève" />
      </div>
      {terme.length >= 2 && data ? (
        data.length ? (
          <Liste>
            {data.map((e) => (
              <button key={e.id} type="button" onClick={() => { onChoix(e); setQ(""); setTerme(""); }}
                className="flex w-full items-center gap-3 px-4 py-2.5 text-left text-sm hover:bg-muted/60">
                <Avatar prenom={e.prenom} nom={e.nom} />
                <span className="min-w-0 flex-1 truncate font-medium">{e.prenom} {e.nom}</span>
                <span className="text-xs text-muted-foreground">{e.classe ?? e.classe_nom ?? "—"}</span>
              </button>
            ))}
          </Liste>
        ) : <p className="text-sm text-muted-foreground">Aucun élève trouvé.</p>
      ) : null}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Fiche élève : personnes autorisées à la sortie                      */
/* ------------------------------------------------------------------ */
export function SortiesEleve({ eleve }: { eleve: Eleve & { sortie_autonome?: boolean } }) {
  const { peut } = useAuth();
  const rafraichir = useRafraichir();
  const gerer = peut("responsables.gerer");
  const [ouvert, setOuvert] = useState(false);
  const [f, setF] = useState({ nom: "", lien: "", telephone: "", piece: "", valable_jusqu: "", photo: "" });
  const [envoi, setEnvoi] = useState(false);
  const { data } = useQuery({ queryKey: ["personnes", eleve.id], queryFn: () => api<Personne[]>(`/api/eleves/${eleve.id}/personnes-autorisees`) });

  async function ajouter(e: FormEvent) {
    e.preventDefault();
    setEnvoi(true);
    try {
      await post(`/api/eleves/${eleve.id}/personnes-autorisees`, { ...f, valable_jusqu: f.valable_jusqu || null, photo: f.photo || null });
      toast.success(`${f.nom} peut désormais venir chercher ${eleve.prenom}`);
      rafraichir("personnes");
      setOuvert(false);
      setF({ nom: "", lien: "", telephone: "", piece: "", valable_jusqu: "", photo: "" });
    } catch (err) { toast.error(messageErreur(err)); } finally { setEnvoi(false); }
  }
  async function agir(fn: () => Promise<unknown>, message: string) {
    try { await fn(); toast.success(message); rafraichir("personnes", "eleve", "eleves"); } catch (err) { toast.error(messageErreur(err)); }
  }

  if (!data?.length && !gerer) return null;
  return (
    <Section titre="Sortie de l'école" action={gerer ? <Button size="sm" variant="secondary" onClick={() => setOuvert(true)}><UserPlus /> Autoriser une personne</Button> : undefined}>
      <div className="space-y-3">
        {gerer ? (
          <label className="flex items-center justify-between gap-3 rounded-xl border p-3 text-sm">
            <span><span className="block font-medium">Sortie autonome</span><span className="text-xs text-muted-foreground">Les parents autorisent {eleve.prenom} à quitter l'école sans accompagnateur.</span></span>
            <Switch checked={!!eleve.sortie_autonome} onCheckedChange={(v) => agir(() => patch(`/api/eleves/${eleve.id}`, { sortie_autonome: v }), v ? "Sortie autonome autorisée" : "Sortie autonome retirée")} />
          </label>
        ) : eleve.sortie_autonome ? <Pastille ton="bleu">Autorisé à sortir seul</Pastille> : null}
        {data?.length ? (
          <Liste>
            {data.map((p) => (
              <div key={p.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
                {p.photo ? <img src={p.photo} alt="" className="size-12 rounded-lg object-cover" /> : <Avatar prenom={p.nom} nom="" />}
                <div className="min-w-0 flex-1">
                  <div className="font-medium">{p.nom} <span className="text-xs font-normal text-muted-foreground">{p.lien ? `· ${p.lien}` : ""}</span></div>
                  <div className="text-xs text-muted-foreground">{[p.telephone, p.piece ? `pièce ${p.piece}` : "", p.valable_jusqu ? `jusqu'au ${date(p.valable_jusqu)}` : ""].filter(Boolean).join(" · ") || "Sans limite de durée"}</div>
                </div>
                <Pastille ton={p.valable ? "vert" : "gris"}>{p.valable ? "Autorisée" : p.active ? "Expirée" : "Suspendue"}</Pastille>
                {gerer ? (
                  <>
                    <Button size="sm" variant="ghost" onClick={() => agir(() => patch(`/api/personnes-autorisees/${p.id}`, { active: !p.active }), p.active ? "Autorisation suspendue" : "Autorisation rétablie")}>{p.active ? "Suspendre" : "Rétablir"}</Button>
                    <Button size="sm" variant="ghost" className="text-destructive" onClick={() => { if (window.confirm(`Retirer ${p.nom} des personnes autorisées ?`)) agir(() => supprimer(`/api/personnes-autorisees/${p.id}`), "Autorisation retirée"); }}>Retirer</Button>
                  </>
                ) : null}
              </div>
            ))}
          </Liste>
        ) : <p className="text-sm text-muted-foreground">Seuls les parents et tuteurs ci-dessus peuvent venir chercher {eleve.prenom}. Ajoutez la nounou, un oncle, le chauffeur…</p>}
      </div>
      <Dialog open={ouvert} onOpenChange={setOuvert}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Autoriser une personne</DialogTitle>
            <DialogDescription>Avec l'accord écrit d'un parent. Sa photo s'affichera au portail au moment de la sortie.</DialogDescription>
          </DialogHeader>
          <form onSubmit={ajouter} className="grid gap-4 sm:grid-cols-2">
            <Champ label="Nom complet" className="sm:col-span-2"><Input required value={f.nom} onChange={(e) => setF({ ...f, nom: e.target.value })} /></Champ>
            <Champ label="Lien avec l'élève"><Input value={f.lien} onChange={(e) => setF({ ...f, lien: e.target.value })} placeholder="Tante, chauffeur…" /></Champ>
            <Champ label="Téléphone"><Input inputMode="tel" value={f.telephone} onChange={(e) => setF({ ...f, telephone: e.target.value })} /></Champ>
            <Champ label="N° de pièce d'identité"><Input value={f.piece} onChange={(e) => setF({ ...f, piece: e.target.value })} /></Champ>
            <Champ label="Valable jusqu'au (facultatif)"><Input type="date" min={aujourdhui()} value={f.valable_jusqu} onChange={(e) => setF({ ...f, valable_jusqu: e.target.value })} /></Champ>
            <Champ label="Photo" className="sm:col-span-2" aide="Prise avec le téléphone : elle est réduite avant l'envoi.">
              <div className="flex items-center gap-3">
                {f.photo ? <img src={f.photo} alt="" className="size-14 rounded-lg object-cover" /> : null}
                <Input type="file" accept="image/*" capture="user" onChange={async (e) => {
                  const fichier = e.target.files?.[0];
                  if (fichier) try { setF({ ...f, photo: await reduirePhoto(fichier) }); } catch (err) { toast.error(messageErreur(err)); }
                }} />
              </div>
            </Champ>
            <DialogFooter className="sm:col-span-2">
              <Button type="button" variant="secondary" onClick={() => setOuvert(false)}>Retour</Button>
              <Button type="submit" disabled={envoi}>Autoriser</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </Section>
  );
}

/* ------------------------------------------------------------------ */
/* Fiche élève : dossier médical                                       */
/* ------------------------------------------------------------------ */
type Dossier = {
  niveau: "aucun" | "surveiller" | "vital"; alerte: string; groupe_sanguin: string; allergies: string; maladies: string;
  traitements: string; conduite: string; medecin: string; contact_urgence: string; maj_le: string | null; maj_par: string | null;
  anciennes_notes: string;
};
const CHAMPS_DOSSIER: [keyof Dossier, string, string][] = [
  ["allergies", "Allergies", "Arachide, pénicilline, piqûres…"],
  ["maladies", "Maladies chroniques", "Asthme, drépanocytose, diabète, épilepsie…"],
  ["traitements", "Traitements en cours", "Nom, dose, heure de prise à l'école"],
  ["conduite", "Que faire en cas de crise", "Gestes à faire, où se trouve le médicament"],
  ["medecin", "Médecin traitant", "Nom et téléphone"],
  ["contact_urgence", "Personne à prévenir en urgence", "Nom et téléphone"],
];

export function SanteEleve({ eleve }: { eleve: Eleve }) {
  const { peut } = useAuth();
  const rafraichir = useRafraichir();
  const [ouvert, setOuvert] = useState(false);
  const [f, setF] = useState<Dossier | null>(null);
  const [envoi, setEnvoi] = useState(false);
  // Le dossier complet n'est chargé (et sa consultation journalisée) que si on l'ouvre
  const { data } = useQuery({ queryKey: ["sante", eleve.id], enabled: ouvert, queryFn: () => api<Dossier>(`/api/eleves/${eleve.id}/sante`) });
  useEffect(() => { if (data) setF(data); }, [data]);
  if (!peut("sante.voir")) return null;
  const lecture = !peut("sante.gerer");

  async function enregistrer(e: FormEvent) {
    e.preventDefault();
    if (!f) return;
    setEnvoi(true);
    try {
      await remplacer(`/api/eleves/${eleve.id}/sante`, f);
      toast.success("Dossier médical enregistré");
      rafraichir("sante", "eleve", "eleves");
      setOuvert(false);
    } catch (err) { toast.error(messageErreur(err)); } finally { setEnvoi(false); }
  }
  const champ = (c: keyof Dossier) => ({ value: (f?.[c] as string) ?? "", disabled: lecture, onChange: (e: { target: { value: string } }) => setF({ ...f!, [c]: e.target.value }) });

  return (
    <Section titre="Santé" action={<Button size="sm" variant="secondary" onClick={() => setOuvert(true)}><HeartPulse /> Dossier médical</Button>}>
      <p className="text-sm text-muted-foreground">Dossier chiffré, réservé aux personnes habilitées : chaque ouverture est inscrite au journal. Seule la consigne courte est visible du portail, de la cantine et des enseignants.</p>
      <Dialog open={ouvert} onOpenChange={setOuvert}>
        <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle>Dossier médical de {eleve.prenom} {eleve.nom}</DialogTitle>
            <DialogDescription>{f?.maj_le ? `Mis à jour le ${date(f.maj_le)}${f.maj_par ? ` par ${f.maj_par}` : ""}.` : "Aucune information enregistrée pour l'instant."}</DialogDescription>
          </DialogHeader>
          {f ? (
            <form onSubmit={enregistrer} className="grid gap-4 sm:grid-cols-2">
              <Champ label="Niveau de vigilance">
                <Choix value={f.niveau} disabled={lecture} onChange={(e) => setF({ ...f, niveau: e.target.value as Dossier["niveau"] })}>
                  <option value="aucun">Rien à signaler</option>
                  <option value="surveiller">À surveiller</option>
                  <option value="vital">Risque vital</option>
                </Choix>
              </Champ>
              <Champ label="Groupe sanguin"><Input {...champ("groupe_sanguin")} placeholder="O+, AS…" /></Champ>
              {f.niveau !== "aucun" ? (
                <Champ label="Consigne courte (visible au portail, à la cantine, en classe)" className="sm:col-span-2">
                  <Input {...champ("alerte")} required maxLength={160} placeholder="ex. Allergie à l'arachide : ne rien servir qui en contient" />
                </Champ>
              ) : null}
              {CHAMPS_DOSSIER.map(([c, libelle, aide]) => (
                <Champ key={c} label={libelle}><Textarea rows={2} {...champ(c)} placeholder={aide} /></Champ>
              ))}
              {f.anciennes_notes ? <p className="rounded-lg bg-muted p-3 text-sm sm:col-span-2"><b>Anciennes notes de la fiche :</b> {f.anciennes_notes}</p> : null}
              <DialogFooter className="sm:col-span-2">
                <Button type="button" variant="secondary" onClick={() => setOuvert(false)}>Fermer</Button>
                {lecture ? null : <Button type="submit" disabled={envoi}>Enregistrer</Button>}
              </DialogFooter>
            </form>
          ) : <p className="text-muted-foreground">Chargement…</p>}
        </DialogContent>
      </Dialog>
    </Section>
  );
}

/* ------------------------------------------------------------------ */
/* Discipline et mérites                                               */
/* ------------------------------------------------------------------ */
export function LigneFait({ f, action }: { f: Fait; action?: ReactNode }) {
  const merite = f.nature === "merite";
  return (
    <div className="flex flex-wrap items-start gap-3 px-4 py-3">
      <span className={cn("mt-0.5 grid size-8 shrink-0 place-items-center rounded-full", merite ? "bg-[#e2f4e2] text-[#0b6b0b]" : f.gravite === 3 ? "bg-[#fbe6e6] text-[#a32b2b]" : "bg-or-soft text-[#7a5600]")}>
        {merite ? <Award className="size-4" /> : f.gravite === 3 ? <ShieldAlert className="size-4" /> : <TriangleAlert className="size-4" />}
      </span>
      <div className="min-w-0 flex-1">
        <div className="font-medium">{f.categorie_libelle} <span className="text-xs font-normal text-muted-foreground">· {f.eleve_nom} · {f.classe}</span></div>
        {f.description ? <p className="text-sm text-muted-foreground">{f.description}</p> : null}
        <div className="mt-0.5 text-xs text-muted-foreground">{date(f.date)} · {f.par_nom}{f.sanction_libelle ? ` · ${f.sanction_libelle}` : ""}{f.parents_informes ? " · parents informés" : ""}</div>
      </div>
      <Pastille ton={merite ? "vert" : f.gravite === 3 ? "rouge" : "or"}>{f.points > 0 ? `+${f.points}` : f.points} pt{Math.abs(f.points) > 1 ? "s" : ""}</Pastille>
      {action}
    </div>
  );
}

export function NouveauFait({ eleve, catalogue, ouvert, fermer }: {
  eleve: EleveCourt | null; catalogue?: Discipline["catalogue"]; ouvert: boolean; fermer: () => void;
}) {
  const rafraichir = useRafraichir();
  const vide = { nature: "incident", categorie: "", gravite: "1", description: "", sanction: "", date: aujourdhui(), informer: true };
  const [f, setF] = useState(vide);
  const [envoi, setEnvoi] = useState(false);
  const categories = f.nature === "incident" ? catalogue?.incidents : catalogue?.merites;
  async function valider(e: FormEvent) {
    e.preventDefault();
    if (!eleve) return;
    setEnvoi(true);
    try {
      await post("/api/discipline", { ...f, eleve: eleve.id, gravite: Number(f.gravite), sanction: f.nature === "merite" ? "" : f.sanction });
      toast.success(f.nature === "merite" ? "Mérite attribué" : "Incident enregistré");
      rafraichir("discipline");
      setF(vide);
      fermer();
    } catch (err) { toast.error(messageErreur(err)); } finally { setEnvoi(false); }
  }
  return (
    <Dialog open={ouvert} onOpenChange={(o) => { if (!o) fermer(); }}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{eleve ? `${eleve.prenom} ${eleve.nom}` : "Nouveau fait"}</DialogTitle>
          <DialogDescription>Un incident retire des points, un mérite en ajoute. Les parents sont prévenus si vous le souhaitez.</DialogDescription>
        </DialogHeader>
        <form onSubmit={valider} className="grid gap-4 sm:grid-cols-2">
          <div className="flex gap-2 sm:col-span-2">
            {([["incident", "Incident"], ["merite", "Mérite"]] as const).map(([v, l]) => (
              <button key={v} type="button" onClick={() => setF({ ...f, nature: v, categorie: "" })}
                className={cn("flex-1 rounded-lg border px-3 py-2 text-sm font-medium", f.nature === v ? "border-primary bg-primary text-primary-foreground" : "bg-card")}>{l}</button>
            ))}
          </div>
          <Champ label="Catégorie">
            <Choix required value={f.categorie} onChange={(e) => setF({ ...f, categorie: e.target.value })}>
              <option value="">Choisir…</option>
              {Object.entries(categories ?? {}).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </Choix>
          </Champ>
          <Champ label={f.nature === "merite" ? "Importance" : "Gravité"}>
            <Choix value={f.gravite} onChange={(e) => setF({ ...f, gravite: e.target.value })}>
              <option value="1">{f.nature === "merite" ? "Encouragement (+1)" : "Léger (−1)"}</option>
              <option value="2">{f.nature === "merite" ? "Félicitations (+3)" : "Sérieux (−3)"}</option>
              <option value="3">{f.nature === "merite" ? "Exceptionnel (+6)" : "Grave (−6)"}</option>
            </Choix>
          </Champ>
          <Champ label="Que s'est-il passé ?" className="sm:col-span-2"><Textarea rows={3} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} placeholder="Les faits, sans jugement" /></Champ>
          {f.nature === "incident" ? (
            <Champ label="Sanction">
              <Choix value={f.sanction} onChange={(e) => setF({ ...f, sanction: e.target.value })}>
                <option value="">Aucune</option>
                {Object.entries(catalogue?.sanctions ?? {}).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </Choix>
            </Champ>
          ) : null}
          <Champ label="Date"><Input type="date" max={aujourdhui()} value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} /></Champ>
          <label className="flex items-center gap-2 text-sm sm:col-span-2"><Switch checked={f.informer} onCheckedChange={(v) => setF({ ...f, informer: v })} /> Prévenir les parents</label>
          <DialogFooter className="sm:col-span-2">
            <Button type="button" variant="secondary" onClick={fermer}>Retour</Button>
            <Button type="submit" disabled={envoi || !eleve}>Enregistrer</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export function DisciplineEleve({ eleve }: { eleve: Eleve }) {
  const { peut } = useAuth();
  const [ouvert, setOuvert] = useState(false);
  const { data } = useQuery({ queryKey: ["discipline", "eleve", eleve.id], enabled: peut("discipline.voir"), queryFn: () => api<Discipline>(`/api/discipline?eleve=${eleve.id}`) });
  if (!peut("discipline.voir") || !data) return null;
  return (
    <Section titre="Vie scolaire" action={
      <span className="flex items-center gap-2">
        <Pastille ton={data.points < 0 ? "rouge" : data.points > 0 ? "vert" : "gris"}>{data.points > 0 ? "+" : ""}{data.points} pts</Pastille>
        {peut("discipline.saisir") && eleve.classe ? <Button size="sm" variant="secondary" onClick={() => setOuvert(true)}>Signaler un fait</Button> : null}
      </span>}>
      {data.faits.length ? <Liste>{data.faits.map((f) => <LigneFait key={f.id} f={f} />)}</Liste>
        : <p className="text-sm text-muted-foreground">Aucun incident ni mérite cette année.</p>}
      <NouveauFait eleve={{ id: eleve.id, prenom: eleve.prenom, nom: eleve.nom, matricule: eleve.matricule }} catalogue={data.catalogue} ouvert={ouvert} fermer={() => setOuvert(false)} />
    </Section>
  );
}

export const heure = (iso: string) => new Date(iso).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
