import { useQuery } from "@tanstack/react-query";
import { HeartPulse, Printer, ShieldCheck, UsersRound } from "lucide-react";
import { EnTete, Indicateur, Liste, Section } from "@/components/design";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

type Traitement = { finalite: string; personnes: string; donnees: string; base_legale: string; destinataires: string; conservation: string; mesures: string };
type Registre = {
  responsable: { nom: string; ville: string; telephone: string };
  traitements: Traitement[];
  volumes: { eleves: number; parents: number; dossiers_sante: number };
  hebergement: string;
  droits: string[];
};

/** Registre des traitements (loi 2008-12) : à tenir à jour, à présenter à la CDP et aux familles qui le demandent. */
export function ProtectionDonnees() {
  const { data } = useQuery({ queryKey: ["registre-cdp"], queryFn: () => api<Registre>("/api/conformite/registre") });
  return (
    <div className="space-y-7">
      <EnTete titre="Données personnelles (CDP)"
        sousTitre="Registre des traitements de l'établissement au sens de la loi n° 2008-12. Les durées de conservation proposées sont à valider par la direction."
        actions={<Button variant="secondary" onClick={() => window.print()}><Printer /> Imprimer</Button>} />
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Indicateur icone={UsersRound} valeur={data?.volumes.eleves ?? "–"} libelle="élèves" />
        <Indicateur icone={UsersRound} valeur={data?.volumes.parents ?? "–"} libelle="parents et tuteurs" ton="bleu" />
        <Indicateur icone={HeartPulse} valeur={data?.volumes.dossiers_sante ?? "–"} libelle="dossiers santé (chiffrés)" ton="rose" />
        <Indicateur icone={ShieldCheck} valeur="AES-256" libelle="chiffrement des données sensibles" ton="or" />
      </div>
      <Section titre="Traitements">
        <Liste>
          {data?.traitements.map((t) => (
            <div key={t.finalite} className="space-y-1.5 px-4 py-3.5 text-sm">
              <div className="font-medium text-[15px]">{t.finalite}</div>
              <dl className="grid gap-x-4 gap-y-1 sm:grid-cols-[10rem_1fr]">
                <dt className="text-muted-foreground">Personnes</dt><dd>{t.personnes}</dd>
                <dt className="text-muted-foreground">Données</dt><dd>{t.donnees}</dd>
                <dt className="text-muted-foreground">Base légale</dt><dd>{t.base_legale}</dd>
                <dt className="text-muted-foreground">Destinataires</dt><dd>{t.destinataires}</dd>
                <dt className="text-muted-foreground">Conservation</dt><dd>{t.conservation}</dd>
                <dt className="text-muted-foreground">Sécurité</dt><dd>{t.mesures}</dd>
              </dl>
            </div>
          ))}
        </Liste>
      </Section>
      <Section titre="Droits des personnes et formalités">
        <ul className="list-disc space-y-1.5 pl-5 text-sm">
          {data?.droits.map((d) => <li key={d}>{d}</li>)}
          {data ? <li>{data.hebergement}</li> : null}
        </ul>
        <p className="text-sm text-muted-foreground">
          Responsable du traitement : {data?.responsable.nom}{data?.responsable.ville ? `, ${data.responsable.ville}` : ""}. NexusEcole agit comme sous-traitant.
        </p>
      </Section>
    </div>
  );
}
