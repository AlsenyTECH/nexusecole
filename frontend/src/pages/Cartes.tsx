import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Camera, CreditCard, Nfc, Printer } from "lucide-react";
import { toast } from "sonner";
import { Avatar, Champ, Choix, EnTete, Liste, Pastille } from "@/components/design";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { ecouterNfc, ecrireNfc, nfcDisponible } from "@/lib/nfc";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { api, messageErreur, patch, remplacer } from "@/lib/api";
import { reduirePhoto, usePhoto } from "@/lib/photo";
import { useAnneeActive, useClasses, useRafraichir } from "@/lib/requetes";
import { cn, ouvrirDocument } from "@/lib/utils";

export type CarteImprimable = {
  eleve: { id: number; prenom: string; nom: string; matricule: string; ien?: string; sexe: string; date_naissance: string | null; classe: string; a_photo: boolean };
  carte: { numero: string; version: number; active: boolean; qr: string; nfc?: boolean };
};

type Techno = "qr" | "nfc" | "mixte";
const TECHNOS: { id: Techno; titre: string; texte: string }[] = [
  { id: "qr", titre: "Carte à QR code", texte: "Imprimée à l'école sur papier cartonné ou PVC. Aucun matériel à acheter : un téléphone suffit pour la lire." },
  { id: "mixte", titre: "Puce sans contact + QR code", texte: "Carte PVC à puce, avec le QR code imprimé dessus. La puce pour aller vite, le QR en secours." },
  { id: "nfc", titre: "Puce sans contact seule", texte: "Carte ou bracelet à puce NFC. Lecture par téléphone Android ou lecteur USB, sans caméra." },
];

/** Associe la puce d'une carte sans contact à l'élève : par le téléphone (NFC) ou par un lecteur USB. */
function AssocierPuce({ c, fermer }: { c: CarteImprimable; fermer: () => void }) {
  const rafraichir = useRafraichir();
  const [serie, setSerie] = useState("");
  const [etat, setEtat] = useState(nfcDisponible() ? "Approchez la carte du dos du téléphone…" : "");
  const [occupe, setOccupe] = useState(false);
  async function associer(uid: string | null) {
    setOccupe(true);
    try {
      await remplacer(`/api/eleves/${c.eleve.id}/carte`, { uid });
      toast.success(uid ? `Puce associée à ${c.eleve.prenom}.` : "Puce dissociée.");
      rafraichir("cartes", "carte");
      if (!uid) fermer();
      return true;
    } catch (e) { toast.error(messageErreur(e)); return false; } finally { setOccupe(false); }
  }
  useEffect(() => {
    if (!nfcDisponible()) return;
    const arret = new AbortController();
    let fait = false;
    ecouterNfc(async (p) => {
      if (fait || !p.serie) return;
      fait = true;
      setSerie(p.serie);
      if (!(await associer(p.serie))) { fait = false; return; }
      // On écrit aussi le jeton signé sur la puce : au contrôle, jeton et puce doivent correspondre
      setEtat("Puce associée. Gardez la carte en place une seconde de plus…");
      try { await ecrireNfc(c.carte.qr, arret.signal); setEtat("Carte prête : puce associée et jeton signé écrit."); }
      catch { setEtat("Puce associée. Le jeton signé n'a pas pu être écrit (carte protégée en écriture) : elle fonctionne quand même."); }
    }, arret.signal).catch(() => setEtat("NFC indisponible sur ce téléphone : saisissez le numéro de la puce ou utilisez un lecteur USB."));
    return () => arret.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return (
    <Dialog open onOpenChange={(o) => !o && fermer()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Carte sans contact de {c.eleve.prenom} {c.eleve.nom}</DialogTitle>
          <DialogDescription>Une puce ne sert qu'à un élève. Si la carte est perdue, « Réémettre » sur sa fiche la rend inutilisable.</DialogDescription>
        </DialogHeader>
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); if (serie.trim()) associer(serie.trim()).then((ok) => ok && fermer()); }}>
          {etat ? <p className="flex items-center gap-2 rounded-lg bg-muted/60 px-3 py-2 text-sm"><Nfc className="size-4 shrink-0" /> {etat}</p> : null}
          <Champ label="Numéro de la puce" aide="Avec un lecteur USB : cliquez dans ce champ, puis posez la carte sur le lecteur.">
            <Input autoFocus value={serie} onChange={(e) => setSerie(e.target.value)} placeholder="04:A2:3B:1C…" className="font-mono" />
          </Champ>
          <DialogFooter>
            {c.carte.nfc ? <Button type="button" variant="ghost" disabled={occupe} onClick={() => associer(null)}>Dissocier la puce</Button> : null}
            <Button type="button" variant="secondary" onClick={fermer}>Fermer</Button>
            <Button type="submit" disabled={occupe || !serie.trim()}>Associer</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/** Cartes scolaires par classe : photos (prises au téléphone) et impression. */
export function Cartes() {
  const { annee } = useAnneeActive();
  const { data: classes = [] } = useClasses(annee?.id);
  const [classe, setClasse] = useState("");
  useEffect(() => { if (!classe && classes.length) setClasse(String(classes[0].id)); }, [classes, classe]);
  const { data } = useQuery({
    queryKey: ["cartes", classe], enabled: !!classe,
    queryFn: () => api<{ cartes: CarteImprimable[] }>(`/api/cartes?classe=${classe}`),
  });
  const { data: regles } = useQuery({ queryKey: ["regles-carte"], queryFn: () => api<{ technologie: Techno }>("/api/cartes/parametres") });
  const rafraichir = useRafraichir();
  const techno = regles?.technologie ?? "qr";
  async function choisir(t: Techno) {
    try { await patch("/api/cartes/parametres", { technologie: t }); rafraichir("regles-carte"); toast.success("Type de carte enregistré."); }
    catch (e) { toast.error(messageErreur(e)); }
  }
  const cartes = data?.cartes ?? [];
  const sansPuce = techno === "qr" ? 0 : cartes.filter((c) => !c.carte.nfc).length;
  const sansPhoto = cartes.filter((c) => !c.eleve.a_photo).length;

  return (
    <div className="space-y-6">
      <EnTete titre="Cartes scolaires" sousTitre="Chaque élève a sa carte, créée automatiquement. Le QR code est signé : il ne peut pas être imité. Les écoles équipées peuvent y associer une puce sans contact."
        actions={classe ? <Button onClick={() => ouvrirDocument(`/cartes/impression?classe=${classe}`)}><Printer /> Imprimer la classe</Button> : null} />
      <div className="grid gap-2 sm:grid-cols-3" role="radiogroup" aria-label="Type de carte">
        {TECHNOS.map((t) => (
          <button key={t.id} type="button" role="radio" aria-checked={techno === t.id} onClick={() => techno !== t.id && choisir(t.id)}
            className={cn("rounded-xl border p-3 text-left transition-colors", techno === t.id ? "border-primary bg-primary-soft/60" : "border-border bg-card hover:border-primary/50")}>
            <span className="flex items-center gap-2 font-semibold">{t.id === "qr" ? <CreditCard className="size-4" /> : <Nfc className="size-4" />} {t.titre}</span>
            <span className="mt-1 block text-xs text-muted-foreground">{t.texte}</span>
          </button>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <Choix value={classe} onChange={(e) => setClasse(e.target.value)} className="w-56" aria-label="Classe">
          {classes.map((c) => <option key={c.id} value={c.id}>{c.nom}</option>)}
        </Choix>
        {sansPhoto ? <Pastille ton="or">{sansPhoto} élève{sansPhoto > 1 ? "s" : ""} sans photo</Pastille> : cartes.length ? <Pastille ton="vert">Toutes les photos sont prises</Pastille> : null}
        {techno !== "qr" && cartes.length ? (sansPuce ? <Pastille ton="or">{sansPuce} carte{sansPuce > 1 ? "s" : ""} sans puce</Pastille> : <Pastille ton="vert">Toutes les puces sont associées</Pastille>) : null}
      </div>
      {cartes.length ? (
        <Liste>{cartes.map((c) => <LigneCarte key={c.eleve.id} c={c} nfc={techno !== "qr"} />)}</Liste>
      ) : <EmptyState icon={CreditCard} title="Aucun élève inscrit dans cette classe" />}
    </div>
  );
}

function LigneCarte({ c, nfc }: { c: CarteImprimable; nfc: boolean }) {
  const [puce, setPuce] = useState(false);
  const rafraichir = useRafraichir();
  const photo = usePhoto(c.eleve.id, c.eleve.a_photo);
  const fichier = useRef<HTMLInputElement>(null);
  async function envoyer(f: File | undefined) {
    if (!f) return;
    try {
      await api(`/api/eleves/${c.eleve.id}/photo`, { method: "PUT", body: JSON.stringify({ image: await reduirePhoto(f) }) });
      rafraichir("cartes", "photo", "carte");
    } catch (e) {
      toast.error(messageErreur(e));
    }
  }
  return (
    <div className="flex items-center gap-3 px-4 py-2.5">
      {photo ? <img src={photo} alt="" className="size-11 rounded-lg object-cover" /> : <Avatar prenom={c.eleve.prenom} nom={c.eleve.nom} />}
      <div className="min-w-0 flex-1">
        <div className="truncate font-medium">{c.eleve.prenom} {c.eleve.nom}</div>
        <div className="text-xs text-muted-foreground"><span className="font-mono">{c.carte.numero}</span> · {c.eleve.matricule}</div>
      </div>
      {!c.carte.active ? <Pastille ton="rouge">Désactivée</Pastille> : null}
      <input ref={fichier} type="file" accept="image/*" capture="user" className="hidden" onChange={(e) => envoyer(e.target.files?.[0])} />
      <Button size="sm" variant={c.eleve.a_photo ? "ghost" : "secondary"} onClick={() => fichier.current?.click()}><Camera /> {c.eleve.a_photo ? "Changer" : "Photo"}</Button>
      {nfc ? <Button size="sm" variant={c.carte.nfc ? "ghost" : "secondary"} onClick={() => setPuce(true)}><Nfc /> {c.carte.nfc ? "Puce associée" : "Associer la puce"}</Button> : null}
      <Button size="sm" variant="ghost" onClick={() => ouvrirDocument(`/cartes/impression?eleve=${c.eleve.id}`)} aria-label="Imprimer sa carte"><Printer /></Button>
      {puce ? <AssocierPuce c={c} fermer={() => setPuce(false)} /> : null}
    </div>
  );
}
