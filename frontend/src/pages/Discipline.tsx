import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Award, Scale, TriangleAlert } from "lucide-react";
import { toast } from "sonner";
import { Choix, EnTete, Indicateur, Liste, Section } from "@/components/design";
import { ChoixEleve, LigneFait, NouveauFait, type Discipline as Donnees, type EleveCourt, type Fait } from "@/components/VieScolaire";
import { Button } from "@/components/ui/button";
import { api, messageErreur, supprimer } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useRafraichir } from "@/lib/requetes";

/** Incidents et mérites de l'année : on valorise autant qu'on sanctionne, et les parents sont tenus au courant. */
export function Discipline() {
  const { moi, peut } = useAuth();
  const rafraichir = useRafraichir();
  const [nature, setNature] = useState("");
  const [eleve, setEleve] = useState<EleveCourt | null>(null);
  const { data } = useQuery({ queryKey: ["discipline", "liste", nature], queryFn: () => api<Donnees>(`/api/discipline${nature ? `?nature=${nature}` : ""}`) });

  async function retirer(f: Fait) {
    if (!window.confirm(`Retirer ce fait du dossier de ${f.eleve_nom} ?`)) return;
    try { await supprimer(`/api/discipline/${f.id}`); toast.success("Fait retiré"); rafraichir("discipline"); } catch (e) { toast.error(messageErreur(e)); }
  }

  return (
    <div className="space-y-6">
      <EnTete titre="Discipline et mérites" sousTitre="Année en cours, pour les classes que vous suivez." />
      {data ? (
        <div className="grid gap-3 sm:grid-cols-3">
          <Indicateur icone={TriangleAlert} valeur={String(data.incidents)} libelle="Incidents" ton="rose" />
          <Indicateur icone={Award} valeur={String(data.merites)} libelle="Mérites" ton="vert" />
          <Indicateur icone={Scale} valeur={`${data.points > 0 ? "+" : ""}${data.points}`} libelle="Solde de points" ton="or" />
        </div>
      ) : null}
      {peut("discipline.saisir") ? (
        <Section titre="Signaler un incident ou attribuer un mérite">
          <ChoixEleve onChoix={setEleve} />
        </Section>
      ) : null}
      <Section titre="Derniers faits" action={
        <Choix value={nature} onChange={(e) => setNature(e.target.value)} className="h-9 w-auto" aria-label="Filtrer">
          <option value="">Tout</option><option value="incident">Incidents</option><option value="merite">Mérites</option>
        </Choix>}>
        {data?.faits.length ? (
          <Liste>
            {data.faits.map((f) => (
              <LigneFait key={f.id} f={f} action={f.par === moi?.id || moi?.role === "directeur"
                ? <Button size="sm" variant="ghost" className="text-destructive" onClick={() => retirer(f)}>Retirer</Button> : undefined} />
            ))}
          </Liste>
        ) : <p className="text-sm text-muted-foreground">Rien à afficher pour l'instant.</p>}
      </Section>
      <NouveauFait eleve={eleve} catalogue={data?.catalogue} ouvert={!!eleve} fermer={() => setEleve(null)} />
    </div>
  );
}
