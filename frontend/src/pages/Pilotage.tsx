import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowDown, ArrowUp } from "lucide-react";
import { EnTete, Section, Squelette } from "@/components/design";
import { api } from "@/lib/api";
import { fcfa } from "@/lib/format";
import { cn } from "@/lib/utils";

export type LigneClasse = {
  id: number; nom: string; niveau: string; effectif: number; filles: number; assiduite: number;
  moyenne?: number; bareme?: number; reussite?: number; recouvrement?: number | null; impayes_echus?: number;
};
type Pilotage = {
  annee: string | null; periode: string | null; effectif: number; filles: number; effectif_precedent: number | null;
  assiduite: number | null; reussite: number | null; classes: LigneClasse[];
  finances: null | { attendu: number; encaisse: number; impayes_echus: number; recouvrement: number | null; recouvrement_echu: number | null; mois: { mois: string; encaisse: number }[] };
};

export const pct = (x: number | null | undefined) => (x == null ? "—" : `${Math.round(x * 100)} %`);
/** Seuils d'alerte : au-dessous du premier, la cellule passe au rouge ; entre les deux, à l'ambre. */
export const SEUILS = { recouvrement: [0.5, 0.75], assiduite: [0.85, 0.93], reussite: [0.4, 0.6] } as const;
export type Mesure = keyof typeof SEUILS;
export const etat = (m: Mesure, v: number | null | undefined) => (v == null ? "vide" : v < SEUILS[m][0] ? "faible" : v < SEUILS[m][1] ? "moyen" : "bon");
const TEINTES = {
  bon: "bg-primary-soft text-accent-foreground",
  moyen: "bg-or-soft text-[#7a5600]",
  faible: "bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-200",
  vide: "text-muted-foreground",
};
const ETIQUETTE = { bon: "", moyen: "à suivre", faible: "alerte", vide: "" };

const nomMois = (k: string) => {
  const [a, m] = k.split("-").map(Number);
  return new Date(a, m - 1, 1).toLocaleDateString("fr-FR", { month: "short" }).replace(".", "");
};

export function Pilotage() {
  const { data: d } = useQuery({ queryKey: ["pilotage"], queryFn: () => api<Pilotage>("/api/pilotage") });
  const [tri, setTri] = useState<{ cle: keyof LigneClasse; sens: 1 | -1 }>({ cle: "nom", sens: 1 });

  const classes = useMemo(() => [...(d?.classes ?? [])].sort((a, b) => {
    const x = a[tri.cle] ?? -1, y = b[tri.cle] ?? -1;
    return (x < y ? -1 : x > y ? 1 : 0) * tri.sens;
  }), [d, tri]);

  if (!d) return <Squelette lignes={6} />;
  if (!d.annee) return <EnTete titre="Tableau du promoteur" sousTitre="Créez l'année scolaire pour voir les indicateurs." />;

  const alertes = d.classes.filter((c) => (["recouvrement", "assiduite", "reussite"] as Mesure[]).some((m) => etat(m, c[m]) === "faible"));
  const evolution = d.effectif_precedent ? d.effectif - d.effectif_precedent : null;
  const f = d.finances;

  const colonnes: { cle: keyof LigneClasse; libelle: string; mesure?: Mesure }[] = [
    { cle: "nom", libelle: "Classe" }, { cle: "effectif", libelle: "Élèves" },
    ...(f ? [{ cle: "recouvrement" as const, libelle: "Échéances payées", mesure: "recouvrement" as const }] : []),
    { cle: "assiduite", libelle: "Présence 30 j", mesure: "assiduite" },
    { cle: "reussite", libelle: "À la moyenne", mesure: "reussite" },
  ];

  return (
    <div className="space-y-8">
      <EnTete titre="Tableau du promoteur" sousTitre={`Année ${d.annee}${d.periode ? `, ${d.periode}` : ""}. Les chiffres se mettent à jour à chaque saisie.`} />

      {/* Le constat d'abord, en phrases : ce qu'un promoteur lit en dix secondes. */}
      <section className="rounded-3xl bg-sidebar p-6 text-sidebar-foreground md:p-8">
        <p className="max-w-3xl font-heading text-2xl font-medium leading-snug md:text-[1.75rem]">
          {d.effectif} élèves{evolution != null ? ` (${evolution >= 0 ? "+" : ""}${evolution} sur un an)` : ""}
          {f?.recouvrement_echu != null ? `, ${pct(f.recouvrement_echu)} des frais échus payés` : ""}
          {d.assiduite != null ? `, ${pct(d.assiduite)} de présence sur 30 jours` : ""}.
        </p>
        <p className="mt-3 max-w-3xl text-sidebar-muted">
          {alertes.length
            ? `${alertes.length} classe${alertes.length > 1 ? "s demandent" : " demande"} votre attention : ${alertes.map((c) => c.nom).join(", ")}.`
            : "Aucune classe sous les seuils d'alerte."}
          {f && f.impayes_echus ? ` Impayés échus : ${fcfa(f.impayes_echus)}.` : ""}
        </p>
        <dl className="mt-6 grid grid-cols-2 gap-x-6 gap-y-4 border-t border-sidebar-border pt-5 text-sm sm:grid-cols-4">
          <div><dt className="text-sidebar-muted">Filles</dt><dd className="mt-0.5 text-lg font-semibold text-white chiffres">{d.effectif ? pct(d.filles / d.effectif) : "—"}</dd></div>
          <div><dt className="text-sidebar-muted">À la moyenne (classes notées)</dt><dd className="mt-0.5 text-lg font-semibold text-white chiffres">{pct(d.reussite)}</dd></div>
          {f ? <>
            <div><dt className="text-sidebar-muted">Encaissé{f.recouvrement != null ? ` (${pct(f.recouvrement)} de l'année)` : ""}</dt><dd className="mt-0.5 text-lg font-semibold text-white chiffres">{fcfa(f.encaisse)}</dd></div>
            <div><dt className="text-sidebar-muted">Attendu sur l'année</dt><dd className="mt-0.5 text-lg font-semibold text-white chiffres">{fcfa(f.attendu)}</dd></div>
          </> : null}
        </dl>
      </section>

      <Section titre="Santé des classes" action={<span className="text-xs text-muted-foreground">Cliquez un titre de colonne pour trier</span>}>
        <div className="overflow-x-auto rounded-2xl border bg-card">
          <table className="w-full min-w-[34rem] text-sm">
            <thead>
              <tr className="border-b text-left text-xs text-muted-foreground">
                {colonnes.map((c) => (
                  <th key={c.cle} className="px-3 py-2.5 font-medium first:pl-4">
                    <button onClick={() => setTri((t) => ({ cle: c.cle, sens: t.cle === c.cle ? (-t.sens as 1 | -1) : c.mesure ? 1 : 1 }))}
                      className="inline-flex items-center gap-1 hover:text-foreground">
                      {c.libelle}
                      {tri.cle === c.cle ? (tri.sens === 1 ? <ArrowUp className="size-3" /> : <ArrowDown className="size-3" />) : null}
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {classes.map((c) => (
                <tr key={c.id} className="border-b last:border-0">
                  <td className="py-2 pl-4 pr-3 font-medium"><Link to={`/eleves?classe=${c.id}`} className="hover:underline">{c.nom}</Link>
                    {c.moyenne != null ? <div className="text-xs font-normal text-muted-foreground chiffres">moyenne {String(c.moyenne).replace(".", ",")}/{c.bareme}</div> : null}
                  </td>
                  <td className="px-3 py-2 chiffres">{c.effectif}<span className="text-xs text-muted-foreground"> ({c.filles} F)</span></td>
                  {colonnes.filter((k) => k.mesure).map((k) => {
                    const v = c[k.cle] as number | null | undefined;
                    const e = etat(k.mesure!, v);
                    return (
                      <td key={k.cle} className="px-1.5 py-1.5">
                        <div className={cn("flex items-baseline justify-between gap-2 rounded-lg px-2.5 py-1.5", TEINTES[e])}
                          title={k.cle === "recouvrement" && c.impayes_echus ? `Impayés échus : ${fcfa(c.impayes_echus)}` : undefined}>
                          <span className="font-semibold chiffres">{pct(v)}</span>
                          <span className="text-[11px]">{ETIQUETTE[e]}</span>
                        </div>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-xs text-muted-foreground">
          Seuils d'alerte : échéances dues payées sous {pct(SEUILS.recouvrement[0])}, présence sous {pct(SEUILS.assiduite[0])}, élèves à la moyenne sous {pct(SEUILS.reussite[0])}.
        </p>
      </Section>

      {f ? <Encaissements mois={f.mois} /> : null}
    </div>
  );
}

/** Une seule série : barres fines, valeur au survol (ou au toucher), tableau lisible par les lecteurs d'écran. */
function Encaissements({ mois }: { mois: { mois: string; encaisse: number }[] }) {
  const [survol, setSurvol] = useState<number | null>(null);
  const max = Math.max(1, ...mois.map((m) => m.encaisse));
  const total = mois.reduce((s, m) => s + m.encaisse, 0);
  const choisi = survol != null ? mois[survol] : null;
  return (
    <Section titre="Encaissements des 12 derniers mois" action={<span className="text-sm text-muted-foreground chiffres">{fcfa(total)}</span>}>
      <div className="rounded-2xl border bg-card p-4">
        <div className="mb-2 h-5 text-sm" aria-live="polite">
          {choisi ? <><b className="chiffres">{fcfa(choisi.encaisse)}</b> <span className="text-muted-foreground">en {nomMois(choisi.mois)} {choisi.mois.slice(0, 4)}</span></> : <span className="text-muted-foreground">Survolez ou touchez un mois</span>}
        </div>
        <div className="relative flex h-40 items-end gap-[2px] border-b border-border" aria-hidden>
          {mois.map((m, i) => (
            <button key={m.mois} type="button" tabIndex={-1} onMouseEnter={() => setSurvol(i)} onMouseLeave={() => setSurvol(null)} onClick={() => setSurvol(i)}
              className="group flex h-full flex-1 items-end justify-center">
              <span className={cn("w-full max-w-7 rounded-t-[4px] transition-colors", survol === i ? "bg-primary-hover" : "bg-primary")}
                style={{ height: m.encaisse ? `${Math.max(2, (m.encaisse / max) * 100)}%` : "0" }} />
            </button>
          ))}
        </div>
        <div className="mt-1.5 flex gap-[2px]" aria-hidden>
          {mois.map((m, i) => <span key={m.mois} className={cn("flex-1 text-center text-[11px]", survol === i ? "font-semibold text-foreground" : "text-muted-foreground")}>{nomMois(m.mois)}</span>)}
        </div>
        <table className="sr-only">
          <caption>Encaissements mensuels</caption>
          <tbody>{mois.map((m) => <tr key={m.mois}><th>{m.mois}</th><td>{fcfa(m.encaisse)}</td></tr>)}</tbody>
        </table>
      </div>
    </Section>
  );
}
