import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Banknote, Building2, ExternalLink, GraduationCap, Network, ReceiptText } from "lucide-react";
import { EmptyState } from "@/components/ui/empty-state";
import { EnTete, Indicateur, Pastille, Section, Squelette } from "@/components/design";
import { api } from "@/lib/api";
import { adresseEcole } from "@/lib/ecole";
import { fcfa } from "@/lib/format";

type Chiffres = {
  eleves: number | null; filles: number | null; classes: number | null; personnel: number | null;
  attendu: number | null; encaisse: number | null; impayes: number | null; encaisse_mois: number | null;
  depenses: number | null; absences_30j: number | null;
};
type EcoleGroupe = Chiffres & { id: number; nom: string; ville: string; statut: string; couleur: string; domaine: string | null; ici: boolean; annee: string | null };
type Donnees = { groupe: string | null; ecoles: EcoleGroupe[]; total?: Chiffres; autres: number };

const argent = (v: number | null | undefined) => (v == null ? "—" : fcfa(v));
const taux = (e: Chiffres) => (e.attendu ? Math.round((100 * (e.encaisse ?? 0)) / e.attendu) : null);

/** Vue d'ensemble du promoteur : ses établissements côte à côte, sans changer d'adresse. */
export function GroupeScolaire() {
  const { data } = useQuery({ queryKey: ["groupe"], queryFn: () => api<Donnees>("/api/groupe") });
  if (!data) return <Squelette />;
  if (!data.groupe || !data.ecoles.length) {
    return (
      <div className="space-y-6">
        <EnTete titre="Groupe scolaire" sousTitre="La vue d'ensemble de vos établissements." />
        <EmptyState icon={Network} title="Cette école n'est rattachée à aucun groupe"
          description="Si vous dirigez plusieurs établissements, demandez à NexusEcole de les réunir dans un groupe : leurs chiffres apparaîtront ici, côte à côte." />
      </div>
    );
  }
  const t = data.total!;
  const max = Math.max(1, ...data.ecoles.map((e) => e.eleves ?? 0));
  return (
    <div className="space-y-6">
      <EnTete titre={data.groupe} sousTitre={`${data.ecoles.length} établissement${data.ecoles.length > 1 ? "s" : ""} que vous dirigez, réunis sur une seule page.`} />
      {data.autres ? (
        <p className="flex items-start gap-2 rounded-xl border border-or/40 bg-or-soft px-4 py-3 text-sm text-[#5c4100]">
          <AlertTriangle className="mt-0.5 size-4 shrink-0" />
          <span>{data.autres} autre{data.autres > 1 ? "s" : ""} établissement{data.autres > 1 ? "s" : ""} du groupe {data.autres > 1 ? "ne sont pas affichés" : "n'est pas affiché"} :
          vous n'y avez pas de compte de direction avec cette adresse e-mail.</span>
        </p>
      ) : null}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Indicateur icone={GraduationCap} valeur={t.eleves ?? "—"} libelle="Élèves inscrits" detail={t.filles != null && t.eleves ? `${Math.round((100 * t.filles) / t.eleves)} % de filles · ${t.classes} classes` : undefined} />
        <Indicateur icone={Banknote} ton="bleu" valeur={argent(t.encaisse)} libelle="Encaissé cette année" detail={taux(t) != null ? `${taux(t)} % de l'attendu` : undefined} />
        <Indicateur icone={AlertTriangle} ton="rose" valeur={argent(t.impayes)} libelle="Impayés échus" />
        <Indicateur icone={ReceiptText} ton="or" valeur={argent(t.depenses)} libelle="Dépenses validées" detail={t.personnel != null ? `${t.personnel} membres du personnel` : undefined} />
      </div>

      <Section titre="Établissement par établissement">
        <div className="grid gap-3 lg:grid-cols-2">
          {data.ecoles.map((e) => (
            <div key={e.id} className="flex flex-col gap-3 rounded-xl border border-border/80 bg-card p-4 shadow-carte">
              <div className="flex items-start gap-3">
                <span className="inline-flex size-10 shrink-0 items-center justify-center rounded-xl text-white" style={{ background: e.couleur }}><Building2 className="size-5" /></span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="truncate font-semibold">{e.nom}</span>
                    {e.ici ? <Pastille ton="vert">vous êtes ici</Pastille> : null}
                    {e.statut === "suspendu" ? <Pastille ton="rouge">suspendu</Pastille> : null}
                  </div>
                  <div className="text-xs text-muted-foreground">{[e.ville, e.annee].filter(Boolean).join(" · ") || "Année scolaire non ouverte"}</div>
                </div>
                {!e.ici && e.domaine ? (
                  <a href={adresseEcole(e.domaine)} target="_blank" rel="noreferrer" className="inline-flex shrink-0 items-center gap-1 text-sm text-primary hover:underline">Ouvrir <ExternalLink className="size-3.5" /></a>
                ) : null}
              </div>
              <div>
                <div className="mb-1 flex items-baseline justify-between text-sm"><span className="text-muted-foreground">Élèves</span><b className="chiffres">{e.eleves ?? 0}</b></div>
                <div className="h-2 overflow-hidden rounded-full bg-muted"><div className="h-full rounded-full" style={{ width: `${(100 * (e.eleves ?? 0)) / max}%`, background: e.couleur }} /></div>
              </div>
              <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
                <div><dt className="text-xs text-muted-foreground">Encaissé (année)</dt><dd className="chiffres font-medium">{argent(e.encaisse)}{taux(e) != null ? <span className="ml-1 text-xs font-normal text-muted-foreground">{taux(e)} %</span> : null}</dd></div>
                <div><dt className="text-xs text-muted-foreground">Encaissé ce mois</dt><dd className="chiffres font-medium">{argent(e.encaisse_mois)}</dd></div>
                <div><dt className="text-xs text-muted-foreground">Impayés échus</dt><dd className="chiffres font-medium text-destructive">{argent(e.impayes)}</dd></div>
                <div><dt className="text-xs text-muted-foreground">Dépenses validées</dt><dd className="chiffres font-medium">{argent(e.depenses)}</dd></div>
                <div><dt className="text-xs text-muted-foreground">Absences (30 jours)</dt><dd className="chiffres font-medium">{e.absences_30j ?? "—"}</dd></div>
                <div><dt className="text-xs text-muted-foreground">Personnel</dt><dd className="chiffres font-medium">{e.personnel ?? "—"}</dd></div>
              </dl>
            </div>
          ))}
        </div>
      </Section>
      <p className="text-xs text-muted-foreground">Chaque école garde ses propres données. Cette page n'affiche que des totaux, et seulement pour les établissements où vous avez un compte de direction actif avec la même adresse e-mail.</p>
    </div>
  );
}
