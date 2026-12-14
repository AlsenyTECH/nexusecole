import { useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { FileBadge2 } from "lucide-react";
import { toast } from "sonner";
import { Champ, Choix, Liste, Pastille, Section } from "@/components/design";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { api, messageErreur, post } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { date } from "@/lib/format";
import { useRafraichir } from "@/lib/requetes";
import { ouvrirDocument } from "@/lib/utils";
import type { Eleve } from "@/lib/types";

export type Certificat = {
  id: number; type: "scolarite" | "radiation" | "exeat"; type_libelle: string; numero: string; code: string;
  emis_le: string; annule_le: string | null; motif_annulation: string; contenu: Record<string, string>;
};

const TYPES = [
  { valeur: "scolarite", libelle: "Certificat de scolarité" },
  { valeur: "exeat", libelle: "Exeat (départ vers un autre établissement)" },
  { valeur: "radiation", libelle: "Certificat de radiation" },
];

/** Certificats signés de l'élève : chacun porte un QR code vérifiable par n'importe qui. */
export function CertificatsEleve({ eleve }: { eleve: Eleve }) {
  const { peut } = useAuth();
  const rafraichir = useRafraichir();
  const [ouvert, setOuvert] = useState(false);
  const [type, setType] = useState("scolarite");
  const [motif, setMotif] = useState("");
  const [destination, setDestination] = useState("");
  const [envoi, setEnvoi] = useState(false);
  const { data } = useQuery({ queryKey: ["certificats", eleve.id], queryFn: () => api<Certificat[]>(`/api/eleves/${eleve.id}/certificats`) });

  async function emettre(e: FormEvent) {
    e.preventDefault();
    setEnvoi(true);
    try {
      const c = await post<Certificat>(`/api/eleves/${eleve.id}/certificats`, { type, motif, destination });
      toast.success(`${c.type_libelle} n° ${c.numero} émis`);
      rafraichir("certificats");
      setOuvert(false); setMotif(""); setDestination("");
      ouvrirDocument(`/certificats/${c.id}`);
    } catch (err) {
      toast.error(messageErreur(err));
    } finally {
      setEnvoi(false);
    }
  }
  async function annuler(c: Certificat) {
    const m = window.prompt(`Motif de l'annulation du certificat ${c.numero} ?`);
    if (!m?.trim()) return;
    try {
      await post(`/api/certificats/${c.id}/annuler`, { motif: m });
      toast.success("Certificat annulé : le QR code l'indiquera désormais.");
      rafraichir("certificats");
    } catch (err) {
      toast.error(messageErreur(err));
    }
  }

  if (!data?.length && !peut("eleves.gerer")) return null;
  return (
    <Section titre="Certificats" action={peut("eleves.gerer") ? <Button size="sm" variant="secondary" onClick={() => setOuvert(true)}><FileBadge2 /> Émettre</Button> : undefined}>
      {data?.length ? (
        <Liste>
          {data.map((c) => (
            <div key={c.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
              <div className="min-w-0 flex-1">
                <div className="font-medium">{c.type_libelle}</div>
                <div className="text-xs text-muted-foreground">n° {c.numero} · {date(c.emis_le)}{c.annule_le ? ` · annulé : ${c.motif_annulation}` : ""}</div>
              </div>
              {c.annule_le ? <Pastille ton="rouge">Annulé</Pastille> : <Pastille ton="vert">Signé</Pastille>}
              <Button size="sm" variant="ghost" onClick={() => ouvrirDocument(`/certificats/${c.id}`)}>Imprimer</Button>
              {!c.annule_le && peut("eleves.gerer") ? <Button size="sm" variant="ghost" className="text-destructive" onClick={() => annuler(c)}>Annuler</Button> : null}
            </div>
          ))}
        </Liste>
      ) : <p className="text-sm text-muted-foreground">Aucun certificat émis. Chaque certificat est signé numériquement et vérifiable par QR code.</p>}
      <Dialog open={ouvert} onOpenChange={setOuvert}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Émettre un certificat</DialogTitle>
            <DialogDescription>Signé par la clé de l'établissement : toute modification du document le rend invalide à la vérification.</DialogDescription>
          </DialogHeader>
          <form onSubmit={emettre} className="space-y-4">
            <Champ label="Type de certificat">
              <Choix value={type} onChange={(e) => setType(e.target.value)}>
                {TYPES.map((t) => <option key={t.valeur} value={t.valeur}>{t.libelle}</option>)}
              </Choix>
            </Champ>
            {type !== "scolarite" ? (
              <>
                <Champ label="Motif du départ"><Input required value={motif} onChange={(e) => setMotif(e.target.value)} placeholder="ex. Déménagement de la famille à Thiès" /></Champ>
                <Champ label="Établissement d'accueil (facultatif)"><Input value={destination} onChange={(e) => setDestination(e.target.value)} placeholder="ex. Lycée Malick Sy de Thiès" /></Champ>
              </>
            ) : null}
            <DialogFooter>
              <Button type="button" variant="secondary" onClick={() => setOuvert(false)}>Retour</Button>
              <Button type="submit" disabled={envoi}>Émettre et imprimer</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </Section>
  );
}
