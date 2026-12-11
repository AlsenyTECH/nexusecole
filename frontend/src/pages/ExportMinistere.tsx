import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, Download, FileSpreadsheet, IdCard, Users } from "lucide-react";
import { toast } from "sonner";
import { Choix, EnTete, Liste, Section } from "@/components/design";
import { Button } from "@/components/ui/button";
import { api, messageErreur, telecharger } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { periodeCourante, useAnneeActive, usePeriodes } from "@/lib/requetes";

type Manque = { eleve_id: number; eleve: string; classe: string };
type Apercu = { annee: string; effectif: number; sans_ien: Manque[]; sans_naissance: Manque[]; classes_sans_niveau: string[] };

/** Remontées au ministère (PLANETE, IEF) : fichiers CSV prêts à téléverser ou à transmettre. */
export function ExportMinistere() {
  const { peut } = useAuth();
  const { annee } = useAnneeActive();
  const { data: periodes } = usePeriodes(annee?.id);
  const [periode, setPeriode] = useState<number | null>(null);
  useEffect(() => { if (!periode && periodes?.length) setPeriode(periodeCourante(periodes)!.id); }, [periodes, periode]);
  const { data: a } = useQuery({ queryKey: ["ministere"], queryFn: () => api<Apercu>("/api/exports/ministere") });
  const [envoi, setEnvoi] = useState<string | null>(null);

  async function prendre(type: string, extra = "") {
    setEnvoi(type);
    try {
      await telecharger(`/api/exports/ministere?type=${type}${extra}`, `${type}-${(a?.annee ?? "").replace(/\s/g, "")}.csv`);
    } catch (e) {
      toast.error(messageErreur(e));
    } finally {
      setEnvoi(null);
    }
  }

  const fichiers = [
    { type: "effectifs", icone: Users, titre: "Effectifs par classe", texte: "Garçons, filles, total et redoublants, avec la ligne de total de l'établissement." },
    { type: "eleves", icone: IdCard, titre: "Fiches des élèves", texte: "IEN, état civil, niveau, classe, redoublant, date d'entrée et ancien établissement." },
  ];
  const aCompleter = (a?.sans_ien.length ?? 0) + (a?.sans_naissance.length ?? 0) + (a?.classes_sans_niveau.length ?? 0);

  return (
    <div className="space-y-6">
      <EnTete titre="Remontées au ministère" sousTitre={`Fichiers pour PLANETE et l'inspection (IEF)${a ? ` · année ${a.annee}, ${a.effectif} élèves` : ""}.`} />

      {a ? (
        aCompleter ? (
          <Section titre="À compléter avant l'envoi">
            <div className="space-y-3 rounded-2xl border border-or/40 bg-or-soft p-4 text-sm text-[#5c4100]">
              {a.sans_ien.length ? <p><b>{a.sans_ien.length} élève(s) sans IEN</b> : l'identifiant national est la clé des remontées.</p> : null}
              {a.sans_naissance.length ? <p><b>{a.sans_naissance.length} élève(s)</b> sans date ou lieu de naissance.</p> : null}
              {a.classes_sans_niveau.length ? <p>Classes sans niveau : <b>{a.classes_sans_niveau.join(", ")}</b> (à renseigner dans Classes et années).</p> : null}
              <Liste>
                {[...a.sans_ien, ...a.sans_naissance.filter((x) => !a.sans_ien.some((y) => y.eleve_id === x.eleve_id))].slice(0, 8).map((m) => (
                  <Link key={m.eleve_id} to={`/eleves/${m.eleve_id}`} className="flex items-center justify-between px-4 py-2 text-foreground hover:bg-muted/50">
                    <span className="font-medium">{m.eleve}</span><span className="text-xs text-muted-foreground">{m.classe} · compléter la fiche</span>
                  </Link>
                ))}
              </Liste>
            </div>
          </Section>
        ) : (
          <p className="flex items-center gap-2 rounded-xl bg-primary-soft p-3 text-sm text-accent-foreground"><CheckCircle2 className="size-4" /> Toutes les fiches sont complètes : les fichiers sont prêts.</p>
        )
      ) : null}

      <div className="grid gap-4 md:grid-cols-3">
        {fichiers.map((f) => (
          <div key={f.type} className="flex flex-col gap-3 rounded-2xl border bg-card p-5">
            <span className="inline-flex size-10 items-center justify-center rounded-xl bg-primary-soft text-accent-foreground"><f.icone className="size-5" /></span>
            <div className="flex-1"><div className="font-semibold">{f.titre}</div><p className="mt-1 text-sm text-muted-foreground">{f.texte}</p></div>
            <Button variant="secondary" onClick={() => prendre(f.type)} disabled={envoi === f.type}><Download /> Télécharger (CSV)</Button>
          </div>
        ))}
        {peut("notes.voir") ? (
          <div className="flex flex-col gap-3 rounded-2xl border bg-card p-5">
            <span className="inline-flex size-10 items-center justify-center rounded-xl bg-primary-soft text-accent-foreground"><FileSpreadsheet className="size-5" /></span>
            <div className="flex-1"><div className="font-semibold">Résultats de la période</div><p className="mt-1 text-sm text-muted-foreground">Moyenne, rang, mention, absences et moyenne par matière de chaque élève.</p></div>
            <div className="flex gap-2">
              <Choix value={periode ?? ""} onChange={(e) => setPeriode(Number(e.target.value))} aria-label="Période">
                {periodes?.map((p) => <option key={p.id} value={p.id}>{p.nom}</option>)}
              </Choix>
              <Button variant="secondary" onClick={() => prendre("resultats", `&periode=${periode}`)} disabled={!periode || envoi === "resultats"}><Download /> CSV</Button>
            </div>
          </div>
        ) : null}
      </div>
      <p className="text-xs text-muted-foreground">Séparateur « ; », encodage UTF-8 : le fichier s'ouvre directement dans Excel. Vérifiez les colonnes attendues avec votre IEF avant le premier envoi.</p>
    </div>
  );
}
