import { useRef, useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { Camera, Check, FileImage, PiggyBank, Plus, ReceiptText, Settings2, Sparkles, Trash2, X } from "lucide-react";
import { toast } from "sonner";
import { Champ, Choix, EnTete, Indicateur, Liste, Pastille, Section } from "@/components/design";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { api, messageErreur, post, remplacer, supprimer } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { aujourdhui, date, fcfa } from "@/lib/format";
import { reduireDocument } from "@/lib/photo";
import { useRafraichir } from "@/lib/requetes";

type Depense = {
  id: number; date: string; libelle: string; categorie: string; categorie_libelle: string; montant: number; fournisseur: string;
  moyen: string; moyen_libelle: string; reference: string; note: string; justificatif: boolean; lue_par_ia: boolean;
  statut: "attente" | "validee" | "refusee"; paie: boolean; saisie_par: string; saisie_par_id: number; decidee_par: string; motif_refus: string;
};
type Code = { code: string; libelle: string };
type Reponse = {
  depenses: Depense[]; total: number; a_valider: number; seuil_validation: number; plafond_petite_caisse: number;
  petite_caisse: number; categories: Code[]; moyens: Code[]; fournisseurs: string[];
};
type PetiteCaisse = { solde: number; plafond: number; alerte: boolean; mouvements: { date: string; libelle: string; montant: number; par: string }[] };
type Lecture = { lisible: boolean; fournisseur: string; date: string | null; montant: number; libelle: string; categorie: string; reference: string };

const VIDE = { libelle: "", montant: "", categorie: "autre", moyen: "especes", fournisseur: "", reference: "", note: "", date: aujourdhui() };

/** Tout ce qui sort : chaque dépense a un justificatif, et les grosses attendent une seconde personne. */
export function Depenses() {
  const { peut, moi } = useAuth();
  const rafraichir = useRafraichir();
  const [mois, setMois] = useState(aujourdhui().slice(0, 7));
  const [nouvelle, setNouvelle] = useState(false);
  const [reglages, setReglages] = useState(false);
  const [piece, setPiece] = useState<string | null>(null);
  const { data } = useQuery({ queryKey: ["depenses", mois], queryFn: () => api<Reponse>(`/api/depenses?mois=${mois}`) });
  const { data: attente } = useQuery({
    queryKey: ["depenses", "attente"], enabled: !!data?.a_valider,
    queryFn: () => api<Reponse>("/api/depenses?statut=attente"),
  });
  const { data: caisse } = useQuery({ queryKey: ["petite-caisse"], queryFn: () => api<PetiteCaisse>("/api/petite-caisse") });
  const valide = peut("depenses.valider");

  async function decider(d: Depense, accepter: boolean) {
    const motif = accepter ? "" : prompt(`Motif du refus de « ${d.libelle} » ?`) ?? "";
    if (!accepter && !motif) return;
    try {
      await post(`/api/depenses/${d.id}`, { accepter, motif });
      toast.success(accepter ? "Dépense validée" : "Dépense refusée");
      rafraichir("depenses", "petite-caisse", "tresorerie-ecole");
    } catch (e) { toast.error(messageErreur(e)); }
  }

  async function retirer(d: Depense) {
    if (!confirm(`Retirer « ${d.libelle} » (${fcfa(d.montant)}) ? Le retrait est inscrit au journal.`)) return;
    try {
      await supprimer(`/api/depenses/${d.id}`);
      toast.success("Dépense retirée");
      rafraichir("depenses", "petite-caisse", "tresorerie-ecole");
    } catch (e) { toast.error(messageErreur(e)); }
  }

  async function voirPiece(d: Depense) {
    try { setPiece((await api<{ image: string }>(`/api/depenses/${d.id}`)).image); } catch (e) { toast.error(messageErreur(e)); }
  }

  async function approvisionner() {
    const brut = prompt("Montant remis à la petite caisse (FCFA) ?");
    const montant = Number((brut ?? "").replace(/\s/g, ""));
    if (!montant) return;
    try {
      await post("/api/petite-caisse", { montant });
      toast.success("Petite caisse approvisionnée");
      rafraichir("petite-caisse", "depenses");
    } catch (e) { toast.error(messageErreur(e)); }
  }

  const ligne = (d: Depense, aTraiter = false) => (
    <div key={d.id} className="flex flex-wrap items-center gap-3 px-4 py-3 text-sm">
      <div className="min-w-0 flex-1">
        <div className="font-medium">{d.libelle}{d.fournisseur ? <span className="font-normal text-muted-foreground"> · {d.fournisseur}</span> : null}</div>
        <div className="text-xs text-muted-foreground">
          {date(d.date)} · {d.categorie_libelle} · {d.moyen_libelle}{d.reference ? ` · n° ${d.reference}` : ""} · saisie par {d.saisie_par}
          {d.statut === "refusee" ? ` · refusée : ${d.motif_refus}` : ""}
        </div>
      </div>
      {d.justificatif ? (
        <Button size="sm" variant="ghost" onClick={() => voirPiece(d)}><FileImage /> Pièce</Button>
      ) : d.paie ? <Pastille ton="bleu">Bulletin de paie</Pastille> : <Pastille ton="or">Sans justificatif</Pastille>}
      {d.statut === "attente" ? <Pastille ton="or">À valider</Pastille> : d.statut === "refusee" ? <Pastille ton="rouge">Refusée</Pastille> : null}
      <span className="chiffres w-28 text-right font-semibold">{fcfa(d.montant)}</span>
      {aTraiter && valide ? (
        d.saisie_par_id === moi?.id ? <span className="text-xs text-muted-foreground">à valider par une autre personne</span> : (
          <>
            <Button size="sm" onClick={() => decider(d, true)}><Check /> Valider</Button>
            <Button size="sm" variant="outline" onClick={() => decider(d, false)}><X /> Refuser</Button>
          </>
        )
      ) : null}
      {(valide || (d.statut === "attente" && d.saisie_par_id === moi?.id)) && !aTraiter && !d.paie ? (
        <Button size="icon" variant="ghost" aria-label="Retirer" onClick={() => retirer(d)}><Trash2 /></Button>
      ) : null}
    </div>
  );

  return (
    <div className="space-y-6">
      <EnTete titre="Dépenses" sousTitre="Tout ce qui sort de l'école, avec sa pièce justificative."
        actions={<>
          <Input type="month" value={mois} max={aujourdhui().slice(0, 7)} onChange={(e) => setMois(e.target.value || aujourdhui().slice(0, 7))} className="h-9 w-auto" aria-label="Mois" />
          {valide ? <Button variant="outline" size="icon" aria-label="Seuils" onClick={() => setReglages(true)}><Settings2 /></Button> : null}
          {peut("depenses.saisir") ? <Button onClick={() => setNouvelle(true)}><Plus /> Nouvelle dépense</Button> : null}
        </>} />

      <div className="grid gap-4 sm:grid-cols-3">
        <Indicateur icone={ReceiptText} valeur={fcfa(data?.total ?? 0)} libelle="dépensé ce mois" ton="rose" />
        <Indicateur icone={Check} valeur={String(data?.a_valider ?? 0)} libelle="en attente de validation"
          detail={data ? `au-delà de ${fcfa(data.seuil_validation)}` : undefined} ton="or" />
        <Indicateur icone={PiggyBank} valeur={fcfa(caisse?.solde ?? 0)} libelle="dans la petite caisse"
          detail={caisse?.alerte ? "à réapprovisionner" : caisse ? `${fcfa(caisse.plafond)} max par dépense` : undefined} ton={caisse?.alerte ? "or" : "vert"} />
      </div>

      {attente?.depenses.length ? (
        <Section titre="À valider"><Liste>{attente.depenses.map((d) => ligne(d, true))}</Liste></Section>
      ) : null}

      <Section titre="Dépenses du mois">
        {data?.depenses.length ? <Liste>{data.depenses.map((d) => ligne(d))}</Liste>
          : data ? <EmptyState icon={ReceiptText} title="Aucune dépense ce mois-ci" description="Photographiez une facture : l'application remplit la fiche pour vous." /> : null}
      </Section>

      <Section titre="Petite caisse" action={valide ? <Button size="sm" variant="outline" onClick={approvisionner}><Plus /> Approvisionner</Button> : undefined}>
        {caisse?.mouvements.length ? (
          <Liste>
            {caisse.mouvements.map((m, i) => (
              <div key={i} className="flex items-center gap-3 px-4 py-2.5 text-sm">
                <span className="w-24 text-xs text-muted-foreground">{date(m.date)}</span>
                <span className="min-w-0 flex-1 truncate">{m.libelle} <span className="text-xs text-muted-foreground">· {m.par}</span></span>
                <span className={`chiffres font-semibold ${m.montant < 0 ? "text-destructive" : "text-primary"}`}>{m.montant > 0 ? "+" : "−"}{fcfa(Math.abs(m.montant))}</span>
              </div>
            ))}
          </Liste>
        ) : <p className="text-sm text-muted-foreground">La petite caisse règle les menues dépenses du quotidien. Approvisionnez-la pour commencer.</p>}
      </Section>

      {nouvelle && data ? <NouvelleDepense donnees={data} fermer={() => setNouvelle(false)} /> : null}
      {reglages ? <Seuils fermer={() => setReglages(false)} /> : null}
      <Dialog open={!!piece} onOpenChange={(o) => !o && setPiece(null)}>
        <DialogContent className="max-w-2xl">
          <DialogHeader><DialogTitle>Pièce justificative</DialogTitle><DialogDescription>Photo jointe à la dépense.</DialogDescription></DialogHeader>
          {piece ? <img src={piece} alt="Pièce justificative" className="max-h-[70vh] w-full rounded-lg object-contain" /> : null}
        </DialogContent>
      </Dialog>
    </div>
  );
}

function NouvelleDepense({ donnees, fermer }: { donnees: Reponse; fermer: () => void }) {
  const rafraichir = useRafraichir();
  const fichier = useRef<HTMLInputElement>(null);
  const [f, setF] = useState(VIDE);
  const [photo, setPhoto] = useState<string | null>(null);
  const [lecture, setLecture] = useState<"non" | "en_cours" | "faite">("non");
  const [envoi, setEnvoi] = useState(false);
  const montant = Number(f.montant) || 0;

  async function joindre(file: File | undefined) {
    if (!file) return;
    try {
      const image = await reduireDocument(file);
      setPhoto(image);
      setLecture("en_cours");
      try {
        const l = await post<Lecture>("/api/depenses/lire-facture", { image });
        if (!l.lisible) { toast.info("Pièce jointe, mais illisible : remplissez la fiche à la main."); setLecture("non"); return; }
        setF((a) => ({
          ...a, libelle: l.libelle || a.libelle, montant: l.montant ? String(l.montant) : a.montant, categorie: l.categorie,
          fournisseur: l.fournisseur || a.fournisseur, reference: l.reference || a.reference, date: l.date ?? a.date,
        }));
        setLecture("faite");
        toast.success("Facture lue : vérifiez les montants avant d'enregistrer.");
      } catch { setLecture("non"); /* IA indisponible : la pièce reste jointe, la saisie se fait à la main */ }
    } catch (e) { toast.error(messageErreur(e)); }
  }

  async function enregistrer(e: FormEvent) {
    e.preventDefault();
    setEnvoi(true);
    try {
      const d = await post<Depense>("/api/depenses", { ...f, montant, justificatif: photo, lue_par_ia: lecture === "faite" });
      toast.success(d.statut === "attente" ? "Dépense enregistrée : elle attend la validation de la direction" : "Dépense enregistrée");
      rafraichir("depenses", "petite-caisse", "tresorerie-ecole");
      fermer();
    } catch (err) { toast.error(messageErreur(err)); } finally { setEnvoi(false); }
  }

  return (
    <Dialog open onOpenChange={(o) => !o && fermer()}>
      <DialogContent className="max-w-xl">
        <DialogHeader>
          <DialogTitle>Nouvelle dépense</DialogTitle>
          <DialogDescription>Photographiez la facture ou le reçu : la fiche se remplit toute seule, vous n'avez qu'à vérifier.</DialogDescription>
        </DialogHeader>
        <form onSubmit={enregistrer} className="grid gap-4 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <input ref={fichier} type="file" accept="image/*" capture="environment" hidden onChange={(e) => joindre(e.target.files?.[0])} />
            <Button type="button" variant="outline" className="w-full" onClick={() => fichier.current?.click()} disabled={lecture === "en_cours"}>
              {lecture === "en_cours" ? <><Sparkles className="animate-pulse" /> Lecture de la facture…</>
                : photo ? <><Check /> Pièce jointe{lecture === "faite" ? " et lue" : ""} — changer</> : <><Camera /> Photographier la facture</>}
            </Button>
          </div>
          <Champ label="Objet" className="sm:col-span-2"><Input required value={f.libelle} onChange={(e) => setF({ ...f, libelle: e.target.value })} placeholder="Facture d'électricité, craies, réparation…" /></Champ>
          <Champ label="Montant (FCFA)"><Input required inputMode="numeric" value={f.montant} onChange={(e) => setF({ ...f, montant: e.target.value.replace(/\D/g, "") })} /></Champ>
          <Champ label="Date"><Input type="date" required max={aujourdhui()} value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} /></Champ>
          <Champ label="Catégorie">
            <Choix value={f.categorie} onChange={(e) => setF({ ...f, categorie: e.target.value })}>{donnees.categories.map((c) => <option key={c.code} value={c.code}>{c.libelle}</option>)}</Choix>
          </Champ>
          <Champ label="Payée par" aide={f.moyen === "petite_caisse" ? `Solde : ${fcfa(donnees.petite_caisse)}` : undefined}>
            <Choix value={f.moyen} onChange={(e) => setF({ ...f, moyen: e.target.value })}>{donnees.moyens.map((c) => <option key={c.code} value={c.code}>{c.libelle}</option>)}</Choix>
          </Champ>
          <Champ label="Fournisseur">
            <Input list="fournisseurs" value={f.fournisseur} onChange={(e) => setF({ ...f, fournisseur: e.target.value })} placeholder="SENELEC, Sen'Eau, librairie…" />
            <datalist id="fournisseurs">{donnees.fournisseurs.map((n) => <option key={n} value={n} />)}</datalist>
          </Champ>
          <Champ label="N° de facture ou de reçu"><Input value={f.reference} onChange={(e) => setF({ ...f, reference: e.target.value })} /></Champ>
          {montant > donnees.seuil_validation ? (
            <p className="rounded-lg bg-or-soft px-3 py-2 text-xs text-[#5c4100] sm:col-span-2">
              Au-delà de {fcfa(donnees.seuil_validation)}, la dépense n'est comptée qu'après validation par une personne habilitée, autre que celle qui la saisit.
            </p>
          ) : null}
          <DialogFooter className="sm:col-span-2">
            <Button type="button" variant="outline" onClick={fermer}>Annuler</Button>
            <Button type="submit" disabled={envoi || lecture === "en_cours"}>Enregistrer</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function Seuils({ fermer }: { fermer: () => void }) {
  const rafraichir = useRafraichir();
  type R = { seuil_validation: number; plafond_petite_caisse: number; alerte_petite_caisse: number };
  const { data } = useQuery({ queryKey: ["depenses-reglages"], queryFn: () => api<R>("/api/depenses/reglages") });
  const [f, setF] = useState<R | null>(null);
  const v = f ?? data;
  async function enregistrer(e: FormEvent) {
    e.preventDefault();
    if (!v) return;
    try {
      await remplacer("/api/depenses/reglages", v);
      toast.success("Seuils enregistrés");
      rafraichir("depenses", "depenses-reglages", "petite-caisse");
      fermer();
    } catch (err) { toast.error(messageErreur(err)); }
  }
  const champ = (cle: keyof R, label: string, aide: string) => (
    <Champ label={label} aide={aide}>
      <Input inputMode="numeric" value={v ? String(v[cle]) : ""} onChange={(e) => v && setF({ ...v, [cle]: Number(e.target.value.replace(/\D/g, "")) })} />
    </Champ>
  );
  return (
    <Dialog open onOpenChange={(o) => !o && fermer()}>
      <DialogContent>
        <DialogHeader><DialogTitle>Seuils de contrôle</DialogTitle><DialogDescription>Ils s'appliquent aux dépenses saisies à partir de maintenant.</DialogDescription></DialogHeader>
        <form onSubmit={enregistrer} className="grid gap-4">
          {champ("seuil_validation", "Validation obligatoire au-delà de (FCFA)", "Une seconde personne doit approuver la dépense.")}
          {champ("plafond_petite_caisse", "Plafond d'une sortie de petite caisse (FCFA)", "Au-delà, on paie par la caisse principale ou la banque.")}
          {champ("alerte_petite_caisse", "Alerte de réapprovisionnement (FCFA)", "Vous êtes prévenu quand le solde passe dessous.")}
          <DialogFooter><Button type="button" variant="outline" onClick={fermer}>Annuler</Button><Button type="submit">Enregistrer</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
