import { useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Bus, MapPin, Pencil, Plus, Trash2, TriangleAlert, UserPlus, Users } from "lucide-react";
import { toast } from "sonner";
import { Champ, Choix, EnTete, Indicateur, Liste, Pastille, Section, Squelette } from "@/components/design";
import { ChoixEleve, heure } from "@/components/VieScolaire";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { api, messageErreur, patch, post, remplacer, supprimer } from "@/lib/api";
import { aujourdhui } from "@/lib/format";
import { useRafraichir } from "@/lib/requetes";
import { cn } from "@/lib/utils";

type Arret = { id?: number; nom: string; heure_matin: string | null; heure_soir: string | null; latitude: number | string | null; longitude: number | string | null; eleves?: number };
type Ligne = {
  id: number; nom: string; vehicule: string; immatriculation: string; places: number; telephone: string; actif: boolean;
  chauffeur: number | null; chauffeur_nom: string; accompagnateur: number | null; accompagnateur_nom: string; arrets: Arret[];
};
type Reglages = { prevenir_approche: boolean; minutes_approche: number; prevenir_montee: boolean; prevenir_descente: boolean; vitesse_moyenne: number };
type Lignes = { lignes: Ligne[]; conducteurs: { id: number; nom: string }[]; reglages: Reglages };
type TrajetSuivi = {
  id?: number; sens: "matin" | "soir"; statut: "non_demarre" | "en_cours" | "termine"; total: number; demarre_le?: string; termine_le?: string | null;
  montes?: number; descendus?: number; absents?: number; a_bord?: number; forces?: number; hors_ligne?: number;
  position?: { latitude: number; longitude: number; le: string } | null;
};
type Suivi = { date: string; lignes: { id: number; nom: string; vehicule: string; chauffeur: string; trajets: TrajetSuivi[] }[] };
type Affecte = { id: number; inscription: number; eleve: number; nom: string; classe: string; ligne: number; ligne_nom: string; arret: number; arret_nom: string; sens: string; sens_libelle: string; abonne: boolean };
type Eleves = { eleves: Affecte[]; a_affecter: { inscription: number; eleve: number; nom: string; classe: string }[] };

const ONGLETS = [{ id: "suivi", libelle: "Suivi du jour" }, { id: "lignes", libelle: "Lignes et arrêts" }, { id: "eleves", libelle: "Élèves transportés" }];
const SENS = { matin: "Ramassage du matin", soir: "Retour du soir" };
export const lienCarte = (p: { latitude: number; longitude: number }) => `https://www.google.com/maps?q=${p.latitude},${p.longitude}`;

/** Transport scolaire, côté direction : où sont les cars, qui est monté, lignes, arrêts et élèves. */
export function Transport() {
  const [params, setParams] = useSearchParams();
  const actif = ONGLETS.find((o) => o.id === params.get("onglet")) ?? ONGLETS[0];
  return (
    <div className="space-y-6">
      <EnTete titre="Transport scolaire" sousTitre="Chaque montée et chaque descente est pointée ; les parents sont prévenus quand le car approche." />
      <nav className="-mx-4 flex gap-1 overflow-x-auto px-4 md:mx-0 md:px-0" aria-label="Transport">
        {ONGLETS.map((o) => (
          <button key={o.id} type="button" onClick={() => setParams({ onglet: o.id }, { replace: true })} aria-current={o === actif ? "page" : undefined}
            className={cn("inline-flex shrink-0 items-center gap-2 rounded-full border px-3.5 py-1.5 text-sm font-medium transition-colors",
              o === actif ? "border-primary bg-primary text-primary-foreground" : "border-border bg-card text-muted-foreground hover:text-foreground")}>
            {o.libelle}
          </button>
        ))}
      </nav>
      {actif.id === "suivi" ? <OngletSuivi /> : actif.id === "lignes" ? <OngletLignes /> : <OngletEleves />}
    </div>
  );
}

function OngletSuivi() {
  const [jour, setJour] = useState(aujourdhui());
  const { data } = useQuery({ queryKey: ["transport-suivi", jour], queryFn: () => api<Suivi>(`/api/transport/suivi?date=${jour}`), refetchInterval: jour === aujourdhui() ? 20_000 : false });
  if (!data) return <Squelette lignes={4} />;
  const trajets = data.lignes.flatMap((l) => l.trajets);
  const aBord = trajets.reduce((n, t) => n + (t.statut === "en_cours" ? t.a_bord ?? 0 : 0), 0);
  const alertes = trajets.reduce((n, t) => n + (t.forces ?? 0) + (t.hors_ligne ?? 0), 0);
  return (
    <div className="space-y-6">
      <div className="flex items-center gap-2">
        <Input type="date" value={jour} max={aujourdhui()} onChange={(e) => e.target.value && setJour(e.target.value)} className="w-auto" aria-label="Jour" />
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <Indicateur icone={Bus} valeur={trajets.filter((t) => t.statut === "en_cours").length} libelle="car(s) en route" ton="bleu" />
        <Indicateur icone={Users} valeur={aBord} libelle="élève(s) à bord en ce moment" ton="vert" />
        <Indicateur icone={TriangleAlert} valeur={alertes} libelle="point(s) à vérifier" detail="descentes non pointées, élèves hors ligne" ton={alertes ? "or" : "vert"} />
      </div>
      {!data.lignes.length ? <EmptyState icon={Bus} title="Aucune ligne" description="Créez vos lignes et leurs arrêts dans l'onglet « Lignes et arrêts »." /> : data.lignes.map((l) => (
        <Section key={l.id} titre={l.nom} action={<span className="text-xs text-muted-foreground">{[l.vehicule, l.chauffeur].filter(Boolean).join(" · ") || "sans chauffeur désigné"}</span>}>
          <Liste>
            {l.trajets.map((t) => (
              <div key={t.sens} className="flex flex-wrap items-center gap-x-4 gap-y-2 p-3">
                <div className="min-w-40 flex-1">
                  <div className="font-medium">{SENS[t.sens]}</div>
                  <div className="text-xs text-muted-foreground">
                    {t.statut === "non_demarre" ? `${t.total} élève(s) attendu(s)` : `départ ${heure(t.demarre_le!)}${t.termine_le ? ` · fin ${heure(t.termine_le)}` : ""} · ${t.total} attendu(s)`}
                  </div>
                </div>
                {t.statut === "non_demarre" ? <Pastille ton="gris">Pas encore parti</Pastille> : (
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Pastille ton={t.statut === "en_cours" ? "bleu" : "vert"}>{t.statut === "en_cours" ? `En route · ${t.a_bord} à bord` : "Terminé"}</Pastille>
                    <Pastille ton="gris">{t.montes} monté(s)</Pastille>
                    <Pastille ton="gris">{t.descendus} descendu(s)</Pastille>
                    {t.absents ? <Pastille ton="or">{t.absents} absent(s)</Pastille> : null}
                    {t.forces ? <Pastille ton="rouge">{t.forces} descente(s) non pointée(s)</Pastille> : null}
                    {t.hors_ligne ? <Pastille ton="or">{t.hors_ligne} hors ligne</Pastille> : null}
                    {t.position && t.statut === "en_cours" ? (
                      <Button asChild size="sm" variant="secondary"><a href={lienCarte(t.position)} target="_blank" rel="noreferrer"><MapPin /> Position de {heure(t.position.le)}</a></Button>
                    ) : null}
                  </div>
                )}
              </div>
            ))}
          </Liste>
        </Section>
      ))}
    </div>
  );
}

function OngletLignes() {
  const rafraichir = useRafraichir();
  const { data } = useQuery({ queryKey: ["transport-lignes"], queryFn: () => api<Lignes>("/api/transport/lignes") });
  const [edition, setEdition] = useState<Partial<Ligne> | null>(null);
  if (!data) return <Squelette lignes={4} />;

  async function regler(corps: Partial<Reglages>) {
    try { await remplacer("/api/transport/lignes", corps); rafraichir("transport-lignes"); } catch (e) { toast.error(messageErreur(e)); }
  }
  async function retirer(l: Ligne) {
    if (!confirm(`Supprimer la ligne « ${l.nom} » ?`)) return;
    try { await supprimer(`/api/transport/lignes/${l.id}`); toast.success("Ligne supprimée"); rafraichir("transport-lignes", "transport-suivi"); } catch (e) { toast.error(messageErreur(e)); }
  }
  const r = data.reglages;
  return (
    <div className="space-y-6">
      <div className="flex justify-end"><Button onClick={() => setEdition({ nom: "", vehicule: "", places: 30, arrets: [], actif: true })}><Plus /> Nouvelle ligne</Button></div>
      {!data.lignes.length ? <EmptyState icon={Bus} title="Aucune ligne pour l'instant" description="Une ligne = un car, un chauffeur et ses arrêts dans l'ordre du ramassage du matin." /> : data.lignes.map((l) => (
        <Section key={l.id} titre={l.nom}
          action={<span className="flex items-center gap-1">
            {!l.actif ? <Pastille ton="gris">Désactivée</Pastille> : null}
            <Button size="icon" variant="ghost" aria-label="Modifier" onClick={() => setEdition(l)}><Pencil /></Button>
            <Button size="icon" variant="ghost" aria-label="Supprimer" onClick={() => retirer(l)}><Trash2 /></Button>
          </span>}>
          <p className="mb-2 text-sm text-muted-foreground">
            {[l.vehicule, l.immatriculation, `${l.places} places`, l.chauffeur_nom ? `chauffeur : ${l.chauffeur_nom}` : "sans chauffeur désigné", l.accompagnateur_nom ? `accompagnateur : ${l.accompagnateur_nom}` : ""].filter(Boolean).join(" · ")}
          </p>
          <Liste>
            {l.arrets.map((a, k) => (
              <div key={a.id} className="flex items-center gap-3 p-3">
                <span className="grid size-7 shrink-0 place-items-center rounded-full bg-primary-soft text-xs font-semibold text-primary">{k + 1}</span>
                <div className="min-w-0 flex-1">
                  <div className="truncate font-medium">{a.nom}</div>
                  <div className="text-xs text-muted-foreground">{[a.heure_matin ? `matin ${a.heure_matin.slice(0, 5)}` : "", a.heure_soir ? `soir ${a.heure_soir.slice(0, 5)}` : "", `${a.eleves ?? 0} élève(s)`].filter(Boolean).join(" · ")}</div>
                </div>
                {a.latitude == null ? <Pastille ton="or">Position à enregistrer</Pastille> : <Pastille ton="vert">Géolocalisé</Pastille>}
              </div>
            ))}
            {!l.arrets.length ? <p className="p-3 text-sm text-muted-foreground">Aucun arrêt : modifiez la ligne pour en ajouter.</p> : null}
          </Liste>
        </Section>
      ))}
      <Section titre="Messages aux parents">
        <div className="space-y-3 rounded-2xl border border-border/80 bg-card p-4 shadow-carte">
          {([["prevenir_approche", `« Le car arrive dans ${r.minutes_approche} minutes »`], ["prevenir_montee", "À la montée dans le car"], ["prevenir_descente", "À la descente (arrivée à l'école le matin, arrêt le soir)"]] as const).map(([cle, libelle]) => (
            <label key={cle} className="flex items-center gap-3 text-sm">
              <input type="checkbox" className="size-5 accent-[var(--primary)]" checked={r[cle]} onChange={(e) => regler({ [cle]: e.target.checked })} />
              {libelle}
            </label>
          ))}
          <div className="grid gap-3 sm:grid-cols-2">
            <Champ label="Prévenir combien de minutes avant ?"><Input type="number" min={2} max={30} defaultValue={r.minutes_approche} onBlur={(e) => Number(e.target.value) !== r.minutes_approche && regler({ minutes_approche: Number(e.target.value) })} /></Champ>
            <Champ label="Vitesse moyenne du car (km/h)" aide="Sert à estimer l'arrivée. En ville aux heures de pointe : 15 à 25."><Input type="number" min={5} max={80} defaultValue={r.vitesse_moyenne} onBlur={(e) => Number(e.target.value) !== r.vitesse_moyenne && regler({ vitesse_moyenne: Number(e.target.value) })} /></Champ>
          </div>
          <p className="text-xs text-muted-foreground">Les parents qui ont activé les notifications de l'application sont prévenus gratuitement ; les autres reçoivent un WhatsApp ou un SMS.</p>
        </div>
      </Section>
      {edition ? <FicheLigne ligne={edition} conducteurs={data.conducteurs} fermer={() => setEdition(null)} /> : null}
    </div>
  );
}

function FicheLigne({ ligne, conducteurs, fermer }: { ligne: Partial<Ligne>; conducteurs: { id: number; nom: string }[]; fermer: () => void }) {
  const rafraichir = useRafraichir();
  const [f, setF] = useState({ nom: ligne.nom ?? "", vehicule: ligne.vehicule ?? "", immatriculation: ligne.immatriculation ?? "", places: ligne.places ?? 30,
    telephone: ligne.telephone ?? "", chauffeur: ligne.chauffeur ?? "", accompagnateur: ligne.accompagnateur ?? "", actif: ligne.actif ?? true });
  const [arrets, setArrets] = useState<Arret[]>(ligne.arrets?.length ? ligne.arrets : [{ nom: "", heure_matin: null, heure_soir: null, latitude: null, longitude: null }]);
  const [envoi, setEnvoi] = useState(false);
  const modifier = (k: number, champs: Partial<Arret>) => setArrets((l) => l.map((a, i) => (i === k ? { ...a, ...champs } : a)));
  const deplacer = (k: number, d: number) => setArrets((l) => { const c = [...l]; [c[k], c[k + d]] = [c[k + d], c[k]]; return c; });

  async function enregistrer(e: FormEvent) {
    e.preventDefault();
    setEnvoi(true);
    const corps = { ...f, chauffeur: f.chauffeur || null, accompagnateur: f.accompagnateur || null, arrets: arrets.filter((a) => a.nom.trim()) };
    try {
      await (ligne.id ? patch(`/api/transport/lignes/${ligne.id}`, corps) : post("/api/transport/lignes", corps));
      toast.success("Ligne enregistrée");
      rafraichir("transport-lignes", "transport-suivi", "transport-eleves");
      fermer();
    } catch (err) { toast.error(messageErreur(err), { duration: 7000 }); } finally { setEnvoi(false); }
  }

  return (
    <Dialog open onOpenChange={(o) => !o && fermer()}>
      <DialogContent className="max-h-[92vh] max-w-2xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{ligne.id ? "Modifier la ligne" : "Nouvelle ligne"}</DialogTitle>
          <DialogDescription>Rangez les arrêts dans l'ordre du ramassage du matin : le soir, le car les parcourt en sens inverse.</DialogDescription>
        </DialogHeader>
        <form onSubmit={enregistrer} className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <Champ label="Nom de la ligne"><Input required maxLength={60} value={f.nom} onChange={(e) => setF({ ...f, nom: e.target.value })} placeholder="Ligne Nord" /></Champ>
            <Champ label="Véhicule"><Input maxLength={60} value={f.vehicule} onChange={(e) => setF({ ...f, vehicule: e.target.value })} placeholder="Car 1, minibus…" /></Champ>
            <Champ label="Immatriculation"><Input maxLength={20} value={f.immatriculation} onChange={(e) => setF({ ...f, immatriculation: e.target.value })} /></Champ>
            <Champ label="Places"><Input type="number" min={1} max={200} value={f.places} onChange={(e) => setF({ ...f, places: Number(e.target.value) })} /></Champ>
            <Champ label="Chauffeur" aide={conducteurs.length ? undefined : "Créez d'abord un compte avec le rôle « Chauffeur / accompagnateur » (menu Équipe)."}>
              <Choix value={f.chauffeur} onChange={(e) => setF({ ...f, chauffeur: e.target.value && Number(e.target.value) })}>
                <option value="">— à désigner —</option>
                {conducteurs.map((c) => <option key={c.id} value={c.id}>{c.nom}</option>)}
              </Choix>
            </Champ>
            <Champ label="Accompagnateur (facultatif)">
              <Choix value={f.accompagnateur} onChange={(e) => setF({ ...f, accompagnateur: e.target.value && Number(e.target.value) })}>
                <option value="">— aucun —</option>
                {conducteurs.map((c) => <option key={c.id} value={c.id}>{c.nom}</option>)}
              </Choix>
            </Champ>
            <Champ label="Téléphone à bord" aide="Montré aux parents de la ligne."><Input maxLength={20} inputMode="tel" value={f.telephone} onChange={(e) => setF({ ...f, telephone: e.target.value })} /></Champ>
            <label className="flex items-center gap-3 self-end pb-2 text-sm"><input type="checkbox" className="size-5 accent-[var(--primary)]" checked={f.actif} onChange={(e) => setF({ ...f, actif: e.target.checked })} /> Ligne en service</label>
          </div>
          <div className="space-y-2">
            <h3 className="text-sm font-semibold">Arrêts</h3>
            {arrets.map((a, k) => (
              <div key={a.id ?? `n${k}`} className="space-y-2 rounded-xl border p-3">
                <div className="flex items-center gap-2">
                  <span className="grid size-7 shrink-0 place-items-center rounded-full bg-primary-soft text-xs font-semibold text-primary">{k + 1}</span>
                  <Input value={a.nom} maxLength={80} onChange={(e) => modifier(k, { nom: e.target.value })} placeholder="Nom de l'arrêt (repère connu des parents)" aria-label={`Nom de l'arrêt ${k + 1}`} />
                  <Button type="button" size="icon" variant="ghost" disabled={k === 0} aria-label="Monter" onClick={() => deplacer(k, -1)}><ArrowUp /></Button>
                  <Button type="button" size="icon" variant="ghost" disabled={k === arrets.length - 1} aria-label="Descendre" onClick={() => deplacer(k, 1)}><ArrowDown /></Button>
                  <Button type="button" size="icon" variant="ghost" aria-label="Retirer l'arrêt" onClick={() => setArrets((l) => l.filter((_, i) => i !== k))}><Trash2 /></Button>
                </div>
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                  <Champ label="Heure le matin"><Input type="time" value={a.heure_matin?.slice(0, 5) ?? ""} onChange={(e) => modifier(k, { heure_matin: e.target.value || null })} /></Champ>
                  <Champ label="Heure le soir"><Input type="time" value={a.heure_soir?.slice(0, 5) ?? ""} onChange={(e) => modifier(k, { heure_soir: e.target.value || null })} /></Champ>
                  <Champ label="Latitude"><Input inputMode="decimal" value={a.latitude ?? ""} onChange={(e) => modifier(k, { latitude: e.target.value || null })} placeholder="14.7247" /></Champ>
                  <Champ label="Longitude"><Input inputMode="decimal" value={a.longitude ?? ""} onChange={(e) => modifier(k, { longitude: e.target.value || null })} placeholder="-17.4622" /></Champ>
                </div>
              </div>
            ))}
            <Button type="button" variant="secondary" size="sm" onClick={() => setArrets((l) => [...l, { nom: "", heure_matin: null, heure_soir: null, latitude: null, longitude: null }])}><Plus /> Ajouter un arrêt</Button>
            <p className="text-xs text-muted-foreground">La position est facultative ici : le chauffeur peut l'enregistrer d'un geste quand il est à l'arrêt. Sans elle, les parents sont prévenus quand le car quitte l'arrêt précédent.</p>
          </div>
          <DialogFooter>
            <Button type="button" variant="secondary" onClick={fermer}>Annuler</Button>
            <Button type="submit" disabled={envoi}>Enregistrer</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function OngletEleves() {
  const rafraichir = useRafraichir();
  const { data } = useQuery({ queryKey: ["transport-eleves"], queryFn: () => api<Eleves>("/api/transport/eleves") });
  const { data: lignes } = useQuery({ queryKey: ["transport-lignes"], queryFn: () => api<Lignes>("/api/transport/lignes") });
  const [fiche, setFiche] = useState<{ eleve?: number; inscription?: number; nom: string; id?: number; arret: number | ""; sens: string } | null>(null);
  const [filtre, setFiltre] = useState<number | "">("");
  if (!data || !lignes) return <Squelette lignes={6} />;
  const arrets = lignes.lignes.filter((l) => l.actif).flatMap((l) => l.arrets.map((a) => ({ id: a.id!, libelle: `${l.nom} — ${a.nom}` })));
  const visibles = data.eleves.filter((e) => filtre === "" || e.ligne === filtre);

  async function enregistrer(e: FormEvent) {
    e.preventDefault();
    if (!fiche) return;
    try {
      await post("/api/transport/eleves", { eleve: fiche.eleve, inscription: fiche.inscription, arret: fiche.arret, sens: fiche.sens });
      toast.success(`${fiche.nom} : arrêt enregistré`);
      rafraichir("transport-eleves", "transport-lignes", "transport-suivi");
      setFiche(null);
    } catch (err) { toast.error(messageErreur(err)); }
  }
  async function retirer(a: Affecte) {
    if (!confirm(`Retirer ${a.nom} du transport ?`)) return;
    try { await supprimer(`/api/transport/eleves/${a.id}`); rafraichir("transport-eleves", "transport-lignes"); } catch (err) { toast.error(messageErreur(err)); }
  }

  return (
    <div className="space-y-6">
      {!arrets.length ? <EmptyState icon={Bus} title="Créez d'abord une ligne" description="Les élèves se rattachent à un arrêt d'une ligne." /> : (
        <>
          <Section titre="Ajouter un élève au transport">
            <ChoixEleve onChoix={(e) => setFiche({ eleve: e.id, nom: `${e.prenom} ${e.nom}`, arret: "", sens: "aller_retour" })} />
          </Section>
          {data.a_affecter.length ? (
            <Section titre={`Ont souscrit le transport, sans arrêt (${data.a_affecter.length})`}>
              <Liste>
                {data.a_affecter.map((e) => (
                  <div key={e.inscription} className="flex items-center gap-3 p-3">
                    <div className="min-w-0 flex-1"><div className="truncate font-medium">{e.nom}</div><div className="text-xs text-muted-foreground">{e.classe}</div></div>
                    <Button size="sm" onClick={() => setFiche({ inscription: e.inscription, nom: e.nom, arret: "", sens: "aller_retour" })}><UserPlus /> Choisir l'arrêt</Button>
                  </div>
                ))}
              </Liste>
            </Section>
          ) : null}
          <Section titre={`Élèves transportés (${visibles.length})`}
            action={<Choix value={filtre} onChange={(e) => setFiltre(e.target.value && Number(e.target.value))} aria-label="Ligne">
              <option value="">Toutes les lignes</option>
              {lignes.lignes.map((l) => <option key={l.id} value={l.id}>{l.nom}</option>)}
            </Choix>}>
            <Liste>
              {visibles.map((a) => (
                <div key={a.id} className="flex items-center gap-3 p-3">
                  <div className="min-w-0 flex-1">
                    <div className="truncate font-medium">{a.nom} <span className="text-xs font-normal text-muted-foreground">{a.classe}</span></div>
                    <div className="text-xs text-muted-foreground">{a.ligne_nom} · {a.arret_nom} · {a.sens_libelle.toLowerCase()}</div>
                  </div>
                  {!a.abonne ? <Pastille ton="or">Service non souscrit</Pastille> : null}
                  <Button size="icon" variant="ghost" aria-label="Changer d'arrêt" onClick={() => setFiche({ inscription: a.inscription, id: a.id, nom: a.nom, arret: a.arret, sens: a.sens })}><Pencil /></Button>
                  <Button size="icon" variant="ghost" aria-label="Retirer du transport" onClick={() => retirer(a)}><Trash2 /></Button>
                </div>
              ))}
              {!visibles.length ? <p className="p-3 text-sm text-muted-foreground">Aucun élève sur cette ligne.</p> : null}
            </Liste>
          </Section>
        </>
      )}
      <Dialog open={!!fiche} onOpenChange={(o) => !o && setFiche(null)}>
        <DialogContent>
          <DialogHeader><DialogTitle>{fiche?.nom}</DialogTitle><DialogDescription>À quel arrêt le car le prend-il et le dépose-t-il ?</DialogDescription></DialogHeader>
          <form onSubmit={enregistrer} className="space-y-3">
            <Champ label="Arrêt">
              <Choix required value={fiche?.arret ?? ""} onChange={(e) => setFiche((x) => x && { ...x, arret: Number(e.target.value) })}>
                <option value="">— choisir —</option>
                {arrets.map((a) => <option key={a.id} value={a.id}>{a.libelle}</option>)}
              </Choix>
            </Champ>
            <Champ label="Trajets">
              <Choix value={fiche?.sens ?? "aller_retour"} onChange={(e) => setFiche((x) => x && { ...x, sens: e.target.value })}>
                <option value="aller_retour">Matin et soir</option><option value="matin">Matin seulement</option><option value="soir">Soir seulement</option>
              </Choix>
            </Champ>
            <DialogFooter><Button type="button" variant="secondary" onClick={() => setFiche(null)}>Annuler</Button><Button type="submit" disabled={!fiche?.arret}>Enregistrer</Button></DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
