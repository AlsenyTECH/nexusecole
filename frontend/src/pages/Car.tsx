import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bus, Check, CircleCheck, LocateFixed, MapPin, PhoneCall, ScanLine, School, Undo2, UserX, X } from "lucide-react";
import { toast } from "sonner";
import { EnTete, Liste, Pastille, Section, Squelette } from "@/components/design";
import { Scanner } from "@/components/Scanner";
import { AlerteSante, heure, type AlerteSanteT } from "@/components/VieScolaire";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { api, ErreurApi, messageErreur, post, supprimer } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { envoyerOuGarder } from "@/lib/horsLigne";
import { cn } from "@/lib/utils";

type Etat = "a_prendre" | "attendu" | "a_bord" | "arrive" | "descendu" | "absent";
type Pointage = { id: number; le: string; manuel: boolean };
type EleveCar = {
  id: number; prenom: string; nom: string; classe: string; etat: Etat; hors_ligne: boolean;
  pointages: Partial<Record<"montee" | "descente" | "absent", Pointage>>;
  alerte?: AlerteSanteT; contact?: string; telephone?: string;
};
type ArretCar = { id: number; nom: string; heure: string | null; latitude: number | null; longitude: number | null; desservi: boolean; eleves: EleveCar[] };
export type Feuille = {
  id: number; ligne: { id: number; nom: string; vehicule: string; telephone: string };
  date: string; sens: "matin" | "soir"; sens_libelle: string; statut: "en_cours" | "termine";
  demarre_le: string; termine_le: string | null; prochain: number | null; total: number; a_bord: number; absents: number;
  position: { latitude: number; longitude: number; le: string } | null;
  arrets: ArretCar[]; autres: EleveCar[];
};
type Reponse = Feuille & { pointage?: { id: number; type: string; type_libelle: string; nom: string; alerte: AlerteSanteT }; prevenus?: number; descendus?: number };
type MaLigne = { id: number; nom: string; vehicule: string; arrets: number; trajets: { sens: "matin" | "soir"; libelle: string; id: number | null; statut: string; eleves: number }[] };

const ETATS: Record<Etat, { libelle: string; ton: "vert" | "or" | "rouge" | "bleu" | "gris" }> = {
  a_prendre: { libelle: "À prendre", ton: "gris" }, attendu: { libelle: "Attendu au car", ton: "gris" },
  a_bord: { libelle: "À bord", ton: "bleu" }, arrive: { libelle: "Arrivé à l'école", ton: "vert" },
  descendu: { libelle: "Descendu", ton: "vert" }, absent: { libelle: "Absent", ton: "or" },
};
const ENVOI_POSITION = 20_000;

/** Écran du chauffeur ou de l'accompagnateur : feuille de route du jour, pointage par carte ou au doigt, position du car. */
export function Car() {
  const { moi } = useAuth();
  const client = useQueryClient();
  const [trajet, setTrajet] = useState<number | null>(null);
  const rouvrir = useRef(true);
  const { data: lignes } = useQuery({ queryKey: ["mes-lignes"], queryFn: () => api<MaLigne[]>("/api/transport/mes-lignes") });

  // Un trajet déjà en route (page rechargée, téléphone redémarré) se rouvre tout seul.
  useEffect(() => {
    if (trajet == null && rouvrir.current) {
      const enCours = lignes?.flatMap((l) => l.trajets).find((t) => t.statut === "en_cours");
      if (enCours?.id) setTrajet(enCours.id);
    }
  }, [lignes, trajet]);

  async function demarrer(ligne: number, sens: string) {
    try {
      const f = await post<Feuille>("/api/transport/mes-lignes", { ligne, sens });
      client.setQueryData(["trajet", f.id], f);
      setTrajet(f.id);
    } catch (e) { toast.error(messageErreur(e)); }
  }

  if (trajet != null && moi) return <Route id={trajet} moi={moi.id} fermer={() => { rouvrir.current = false; setTrajet(null); client.invalidateQueries({ queryKey: ["mes-lignes"] }); }} />;
  return (
    <div className="space-y-6">
      <EnTete titre="Mon car" sousTitre="Choisissez votre ligne et le trajet : la liste des élèves s'affiche arrêt par arrêt." />
      {!lignes ? <Squelette lignes={3} /> : !lignes.length ? (
        <EmptyState icon={Bus} title="Aucune ligne ne vous est confiée" description="La direction doit vous désigner comme chauffeur ou accompagnateur d'une ligne." />
      ) : lignes.map((l) => (
        <Section key={l.id} titre={l.nom} action={<span className="text-xs text-muted-foreground">{[l.vehicule, `${l.arrets} arrêts`].filter(Boolean).join(" · ")}</span>}>
          <div className="grid gap-3 sm:grid-cols-2">
            {l.trajets.map((t) => (
              <button key={t.sens} type="button" onClick={() => (t.id ? setTrajet(t.id) : demarrer(l.id, t.sens))}
                className="flex items-center gap-3 rounded-2xl border border-border/80 bg-card p-4 text-left shadow-carte transition-colors hover:border-primary">
                <span className={cn("grid size-11 shrink-0 place-items-center rounded-xl", t.statut === "en_cours" ? "bg-primary text-primary-foreground" : "bg-primary-soft text-primary")}>
                  {t.statut === "termine" ? <CircleCheck className="size-5" /> : <Bus className="size-5" />}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block font-semibold">{t.libelle}</span>
                  <span className="text-sm text-muted-foreground">{t.eleves} élève{t.eleves > 1 ? "s" : ""} · {t.statut === "en_cours" ? "en route" : t.statut === "termine" ? "terminé" : "appuyez pour démarrer"}</span>
                </span>
              </button>
            ))}
          </div>
        </Section>
      ))}
    </div>
  );
}

function Route({ id, moi, fermer }: { id: number; moi: number; fermer: () => void }) {
  const client = useQueryClient();
  const cle = ["trajet", id];
  const { data: f } = useQuery({ queryKey: cle, queryFn: () => api<Feuille>(`/api/transport/trajets/${id}`), refetchInterval: 30_000 });
  const [scan, setScan] = useState(false);
  const [occupe, setOccupe] = useState(false);
  const [intrus, setIntrus] = useState<{ corps: Record<string, unknown>; nom: string } | null>(null);
  const [fin, setFin] = useState<{ verifie: boolean; aBord: { id: number; nom: string }[] | null } | null>(null);
  const [gps, setGps] = useState<"attente" | "actif" | "refuse" | "absent">("attente");
  const dernier = useRef<{ le: number; lat: number; lng: number } | null>(null);
  const enCours = f?.statut === "en_cours";
  const maj = (r: Feuille) => client.setQueryData(cle, r);

  // Position du car : envoyée toutes les 20 secondes tant que le trajet est en route ; l'écran reste allumé.
  useEffect(() => {
    if (!enCours) return;
    if (!("geolocation" in navigator)) { setGps("absent"); return; }
    let verrou: { release: () => Promise<void> } | null = null;
    (navigator as Navigator & { wakeLock?: { request: (t: string) => Promise<{ release: () => Promise<void> }> } }).wakeLock
      ?.request("screen").then((v) => { verrou = v; }).catch(() => {});
    const suivi = navigator.geolocation.watchPosition((p) => {
      setGps("actif");
      const { latitude: lat, longitude: lng } = p.coords;
      const maintenant = Date.now();
      const avant = dernier.current;
      dernier.current = { le: avant?.le ?? 0, lat, lng };
      if (avant && maintenant - avant.le < ENVOI_POSITION) return;
      dernier.current.le = maintenant;
      post<{ prevenus: number }>(`/api/transport/trajets/${id}/position`, { latitude: lat, longitude: lng, leger: true })
        .then((r) => { if (r.prevenus) { toast.success(`${r.prevenus} famille${r.prevenus > 1 ? "s" : ""} prévenue${r.prevenus > 1 ? "s" : ""} : le car arrive`); client.invalidateQueries({ queryKey: cle }); } })
        .catch(() => { /* hors réseau : la prochaine position passera */ });
    }, (e) => setGps(e.code === e.PERMISSION_DENIED ? "refuse" : "attente"), { enableHighAccuracy: true, maximumAge: 10_000, timeout: 30_000 });
    return () => { navigator.geolocation.clearWatch(suivi); verrou?.release().catch(() => {}); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enCours, id]);

  if (!f) return <Squelette lignes={8} />;

  /** Applique tout de suite le pointage à l'écran quand il part en file d'attente (pas de réseau). */
  function localement(eleve: number, type: "montee" | "descente" | "absent") {
    const suite = (e: EleveCar): EleveCar => e.id !== eleve ? e : {
      ...e, pointages: { ...e.pointages, [type]: { id: 0, le: new Date().toISOString(), manuel: true } },
      etat: type === "absent" ? "absent" : type === "montee" ? "a_bord" : f!.sens === "matin" ? "arrive" : "descendu",
    };
    maj({ ...f!, arrets: f!.arrets.map((a) => ({ ...a, eleves: a.eleves.map(suite) })), autres: f!.autres.map(suite) });
  }

  async function pointer(corps: Record<string, unknown>, nom = "") {
    setOccupe(true);
    try {
      const type = corps.type as "montee" | "descente" | "absent" | undefined;
      const libelle = `Car : ${nom || "carte"}${type ? ` (${type})` : ""}`;
      const r = await envoyerOuGarder<Reponse>(`/api/transport/trajets/${id}/pointer`, { ...corps, le: new Date().toISOString() }, libelle, moi,
        corps.eleve && type ? `car-${id}-${corps.eleve}-${type}` : undefined);
      if (r === null) {
        if (corps.eleve && type) localement(Number(corps.eleve), type);
        toast.message("Pas de réseau : pointage gardé sur le téléphone, il partira tout seul.");
        return;
      }
      maj(r);
      setIntrus(null);
      if (r.pointage) {
        const p = r.pointage;
        (p.alerte ? toast.warning : toast.success)(`${p.nom} : ${p.type_libelle.toLowerCase()}${p.alerte ? ` — ${p.alerte.texte}` : ""}`, { duration: p.alerte ? 9000 : 3000 });
      }
    } catch (e) {
      const d = e instanceof ErreurApi && e.status === 409 ? (e.donnees as { confirmer?: boolean; nom?: string; eleve?: number }) : null;
      if (d?.confirmer && d.eleve) setIntrus({ corps: { eleve: d.eleve }, nom: d.nom ?? "" });
      else toast.error(messageErreur(e), { duration: 6000 });
    } finally { setOccupe(false); }
  }

  async function action(nom: string, corps: Record<string, unknown> = {}) {
    setOccupe(true);
    try {
      const r = await post<Reponse>(`/api/transport/trajets/${id}/${nom}`, corps);
      maj(r);
      if (r.prevenus) toast.success(`${r.prevenus} famille${r.prevenus > 1 ? "s" : ""} prévenue${r.prevenus > 1 ? "s" : ""} pour le prochain arrêt`);
      if (r.descendus != null) toast.success(`${r.descendus} élève${r.descendus > 1 ? "s" : ""} descendu${r.descendus > 1 ? "s" : ""} à l'école`);
      return r;
    } catch (e) {
      if (nom === "terminer" && e instanceof ErreurApi && e.status === 409) {
        setFin({ verifie: true, aBord: (e.donnees as { a_bord: { id: number; nom: string }[] }).a_bord });
      } else toast.error(messageErreur(e), { duration: 6000 });
      return null;
    } finally { setOccupe(false); }
  }

  async function annuler(p: Pointage) {
    try { await supprimer(`/api/transport/pointages/${p.id}`); client.invalidateQueries({ queryKey: cle }); } catch (e) { toast.error(messageErreur(e)); }
  }
  function fixerPosition(arret: number) {
    const p = dernier.current;
    if (!p) { toast.error("Position introuvable : activez la localisation du téléphone."); return; }
    action("arret", { arret, fixer_position: true, latitude: p.lat, longitude: p.lng }).then((r) => { if (r) toast.success("Position de l'arrêt enregistrée"); });
  }
  async function terminer(forcer = false) {
    const r = await action("terminer", { car_verifie: true, forcer });
    if (r) { setFin(null); toast.success("Trajet terminé. Merci !"); client.invalidateQueries({ queryKey: ["mes-lignes"] }); }
  }

  const restants = f.arrets.reduce((n, a) => n + a.eleves.filter((e) => e.etat === "a_prendre" || e.etat === "attendu").length, 0);
  const ligneEleve = (e: EleveCar) => {
    const dernierPointage = e.pointages.descente ?? e.pointages.absent ?? e.pointages.montee;
    return (
      <div key={e.id} className="space-y-2 p-3">
        <div className="flex items-center gap-3">
          <div className="min-w-0 flex-1">
            <div className="truncate font-medium">{e.prenom} {e.nom}</div>
            <div className="text-xs text-muted-foreground">{[e.classe, e.hors_ligne ? "hors de cette ligne" : "", dernierPointage ? heure(dernierPointage.le) : ""].filter(Boolean).join(" · ")}</div>
          </div>
          <Pastille ton={ETATS[e.etat].ton}>{ETATS[e.etat].libelle}</Pastille>
          {e.telephone ? <Button asChild size="icon" variant="ghost" aria-label={`Appeler ${e.contact || "le parent"}`}><a href={`tel:${e.telephone}`}><PhoneCall /></a></Button> : null}
        </div>
        <AlerteSante alerte={e.alerte} />
        {enCours ? (
          <div className="flex flex-wrap gap-2">
            {e.etat === "a_prendre" || e.etat === "attendu" ? (
              <>
                <Button size="sm" disabled={occupe} onClick={() => pointer({ eleve: e.id, type: "montee" }, e.prenom)}><Check /> Monté</Button>
                <Button size="sm" variant="secondary" disabled={occupe} onClick={() => pointer({ eleve: e.id, type: "absent" }, e.prenom)}><UserX /> {f.sens === "matin" ? "Pas à l'arrêt" : "Ne prend pas le car"}</Button>
              </>
            ) : null}
            {e.etat === "a_bord" && f.sens === "soir" ? <Button size="sm" disabled={occupe} onClick={() => pointer({ eleve: e.id, type: "descente" }, e.prenom)}><MapPin /> Descendu</Button> : null}
            {e.etat === "absent" ? <Button size="sm" variant="secondary" disabled={occupe} onClick={() => pointer({ eleve: e.id }, e.prenom)}><Check /> Finalement monté</Button> : null}
            {dernierPointage && dernierPointage.id ? <Button size="sm" variant="ghost" onClick={() => annuler(dernierPointage)}><Undo2 /> Annuler</Button> : null}
          </div>
        ) : null}
      </div>
    );
  };

  return (
    <div className="space-y-5">
      <EnTete titre={f.ligne.nom} sousTitre={`${f.sens_libelle} · départ ${heure(f.demarre_le)}${f.termine_le ? ` · terminé à ${heure(f.termine_le)}` : ""}`}
        actions={<Button variant="secondary" onClick={fermer}><X /> Fermer</Button>} />
      <div className="sticky top-0 z-10 -mx-1 flex flex-wrap items-center gap-2 rounded-2xl border border-border/80 bg-card/95 p-3 shadow-carte backdrop-blur">
        <Pastille ton="bleu">{f.a_bord} à bord</Pastille>
        <Pastille ton="gris">{restants} à pointer</Pastille>
        {f.absents ? <Pastille ton="or">{f.absents} absent{f.absents > 1 ? "s" : ""}</Pastille> : null}
        {enCours ? (
          <Pastille ton={gps === "actif" ? "vert" : gps === "attente" ? "gris" : "rouge"}>
            <LocateFixed className="mr-1 inline size-3.5 align-[-2px]" />
            {gps === "actif" ? "Position envoyée" : gps === "attente" ? "Recherche GPS…" : gps === "refuse" ? "Localisation refusée" : "Pas de GPS"}
          </Pastille>
        ) : <Pastille ton="vert">Trajet terminé</Pastille>}
        {enCours ? <Button className="ml-auto" onClick={() => setScan((s) => !s)}><ScanLine /> {scan ? "Fermer le lecteur" : "Lire une carte"}</Button> : null}
      </div>
      {gps === "refuse" && enCours ? <p className="rounded-xl bg-or-soft px-3 py-2 text-sm text-[#5c4100]">Sans la localisation, les parents ne sont pas prévenus de l'arrivée du car. Autorisez-la dans les réglages du navigateur, ou appuyez sur « Arrêt desservi » à chaque arrêt.</p> : null}
      {scan && enCours ? <Scanner occupe={occupe} onLecture={(code) => pointer({ code })} /> : null}

      {f.arrets.map((a, k) => (
        <Section key={a.id} titre={`${k + 1}. ${a.nom}`}
          action={<span className="flex shrink-0 items-center gap-2 whitespace-nowrap text-xs text-muted-foreground">
            {a.heure ? a.heure.slice(0, 5) : null}
            {a.desservi ? <Pastille ton="vert">Desservi</Pastille> : f.prochain === a.id ? <Pastille ton="bleu">Prochain arrêt</Pastille> : null}
          </span>}>
          <Liste>
            {a.eleves.length ? a.eleves.map(ligneEleve) : <p className="p-3 text-sm text-muted-foreground">Aucun élève à cet arrêt pour ce trajet.</p>}
          </Liste>
          {enCours ? (
            <div className="mt-2 flex flex-wrap gap-2">
              {!a.desservi ? <Button size="sm" variant="secondary" disabled={occupe} onClick={() => action("arret", { arret: a.id })}><CircleCheck /> Arrêt desservi, on repart</Button> : null}
              {a.latitude == null ? <Button size="sm" variant="ghost" disabled={occupe} onClick={() => fixerPosition(a.id)}><MapPin /> Je suis à cet arrêt : enregistrer sa position</Button> : null}
            </div>
          ) : null}
        </Section>
      ))}
      {f.autres.length ? <Section titre="Montés sans être inscrits sur la ligne"><Liste>{f.autres.map(ligneEleve)}</Liste></Section> : null}

      {enCours ? (
        <div className="grid gap-2 sm:grid-cols-2">
          {f.sens === "matin" ? <Button size="lg" variant="secondary" disabled={occupe || !f.a_bord} onClick={() => action("arrivee")}><School /> Arrivés à l'école : tous descendent</Button> : null}
          <Button size="lg" disabled={occupe} onClick={() => setFin({ verifie: false, aBord: null })}><CircleCheck /> Terminer le trajet</Button>
        </div>
      ) : null}

      <Dialog open={!!intrus} onOpenChange={(o) => !o && setIntrus(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{intrus?.nom} n'est pas sur cette ligne</DialogTitle>
            <DialogDescription>Si l'enfant monte quand même, notez-le : l'école et ses parents sauront où il est.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="secondary" onClick={() => setIntrus(null)}>Il ne monte pas</Button>
            <Button disabled={occupe} onClick={() => intrus && pointer({ ...intrus.corps, forcer: true }, intrus.nom)}>Il monte dans le car</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={!!fin} onOpenChange={(o) => !o && setFin(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{fin?.aBord ? "Des élèves sont encore notés à bord" : "Terminer le trajet"}</DialogTitle>
            <DialogDescription>
              {fin?.aBord ? "Vérifiez chaque nom. Ne confirmez que si vous avez vu ces élèves descendre." : "Avant de quitter le car, marchez jusqu'au fond et regardez chaque siège : aucun enfant ne doit rester endormi."}
            </DialogDescription>
          </DialogHeader>
          {fin?.aBord ? (
            <ul className="list-disc space-y-0.5 pl-5 text-sm font-medium">{fin.aBord.map((e) => <li key={e.id}>{e.nom}</li>)}</ul>
          ) : (
            <label className="flex items-start gap-3 rounded-xl border p-3 text-sm">
              <input type="checkbox" className="mt-0.5 size-5 accent-[var(--primary)]" checked={!!fin?.verifie} onChange={(e) => setFin((x) => x && { ...x, verifie: e.target.checked })} />
              <span>J'ai fait le tour du car jusqu'au fond : il est vide.</span>
            </label>
          )}
          <DialogFooter>
            <Button variant="secondary" onClick={() => setFin(null)}>Retour</Button>
            {fin?.aBord
              ? <Button disabled={occupe} onClick={() => terminer(true)}>Ils sont bien descendus</Button>
              : <Button disabled={occupe || !fin?.verifie} onClick={() => terminer(false)}>Terminer</Button>}
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
