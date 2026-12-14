import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowDownLeft, ArrowUpRight, Scale, TriangleAlert } from "lucide-react";
import { EnTete, Indicateur, Liste, Section, Squelette } from "@/components/design";
import { api } from "@/lib/api";
import { fcfa } from "@/lib/format";

type Mois = { mois: string; libelle: string; entrees: number; sorties: number; solde: number };
type Reponse = {
  annee: string; entrees: number; sorties: number; solde: number; mois: Mois[]; a_valider: number; petite_caisse: number;
  categories: { categorie: string; libelle: string; total: number; part: number }[]; fournisseurs: { nom: string; total: number }[];
};

/** Ce qui entre, ce qui sort : la vue du promoteur. */
export function Tresorerie() {
  const { data } = useQuery({ queryKey: ["tresorerie-ecole"], queryFn: () => api<Reponse>("/api/tresorerie") });
  if (!data) return <Squelette />;
  const max = Math.max(1, ...data.mois.flatMap((m) => [m.entrees, m.sorties]));
  return (
    <div className="space-y-6">
      <EnTete titre="Trésorerie" sousTitre={`Année ${data.annee} : encaissements des familles et dépenses validées.`} />
      <div className="grid gap-4 sm:grid-cols-3">
        <Indicateur icone={ArrowDownLeft} valeur={fcfa(data.entrees)} libelle="encaissé" ton="vert" />
        <Indicateur icone={ArrowUpRight} valeur={fcfa(data.sorties)} libelle="dépensé" ton="rose" />
        <Indicateur icone={Scale} valeur={fcfa(data.solde)} libelle={data.solde >= 0 ? "d'excédent" : "de déficit"} ton={data.solde >= 0 ? "bleu" : "or"} />
      </div>
      {data.a_valider ? (
        <Link to="/depenses" className="flex items-center gap-2 rounded-xl border border-or/40 bg-or-soft px-4 py-3 text-sm text-[#5c4100]">
          <TriangleAlert className="size-4" /> {data.a_valider} dépense{data.a_valider > 1 ? "s attendent" : " attend"} votre validation.
        </Link>
      ) : null}

      <Section titre="Mois par mois">
        <div className="rounded-xl border border-border/80 bg-card p-4 shadow-carte">
          <div className="mb-3 flex gap-4 text-xs text-muted-foreground">
            <span className="flex items-center gap-1.5"><i className="size-2.5 rounded-sm bg-primary" /> Encaissé</span>
            <span className="flex items-center gap-1.5"><i className="size-2.5 rounded-sm bg-[#d9596b]" /> Dépensé</span>
          </div>
          <div className="space-y-3">
            {data.mois.map((m) => (
              <div key={m.mois} className="grid grid-cols-[5.5rem_1fr_7rem] items-center gap-3 text-sm">
                <span className="text-muted-foreground">{m.libelle}</span>
                <div className="space-y-1">
                  <div className="h-2.5 rounded-sm bg-primary" style={{ width: `${Math.max(m.entrees ? 1 : 0, (100 * m.entrees) / max)}%` }} title={`Encaissé : ${fcfa(m.entrees)}`} />
                  <div className="h-2.5 rounded-sm bg-[#d9596b]" style={{ width: `${Math.max(m.sorties ? 1 : 0, (100 * m.sorties) / max)}%` }} title={`Dépensé : ${fcfa(m.sorties)}`} />
                </div>
                <span className={`chiffres text-right font-semibold ${m.solde < 0 ? "text-destructive" : ""}`}>{m.solde > 0 ? "+" : ""}{fcfa(m.solde)}</span>
              </div>
            ))}
          </div>
        </div>
      </Section>

      <div className="grid gap-6 lg:grid-cols-2">
        <Section titre="Où part l'argent">
          {data.categories.length ? (
            <Liste>
              {data.categories.map((c) => (
                <div key={c.categorie} className="px-4 py-3 text-sm">
                  <div className="flex items-baseline justify-between gap-3">
                    <span className="font-medium">{c.libelle}</span>
                    <span className="chiffres">{fcfa(c.total)} <span className="text-xs text-muted-foreground">· {c.part} %</span></span>
                  </div>
                  <div className="mt-1.5 h-1.5 rounded-full bg-muted"><div className="h-full rounded-full bg-[#d9596b]" style={{ width: `${c.part}%` }} /></div>
                </div>
              ))}
            </Liste>
          ) : <p className="text-sm text-muted-foreground">Aucune dépense enregistrée pour l'instant.</p>}
        </Section>
        <Section titre="Premiers fournisseurs">
          {data.fournisseurs.length ? (
            <Liste>
              {data.fournisseurs.map((f) => (
                <div key={f.nom} className="flex items-center justify-between gap-3 px-4 py-3 text-sm">
                  <span className="font-medium">{f.nom}</span><span className="chiffres">{fcfa(f.total)}</span>
                </div>
              ))}
            </Liste>
          ) : <p className="text-sm text-muted-foreground">Indiquez le fournisseur sur vos dépenses pour suivre ce que vous lui versez.</p>}
        </Section>
      </div>
    </div>
  );
}
