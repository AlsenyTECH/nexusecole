import { useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowLeft, CheckCircle2, Download, FileSpreadsheet, RefreshCw, TriangleAlert, Upload, XCircle } from "lucide-react";
import { toast } from "sonner";
import { EnTete, Pastille, Section } from "@/components/design";
import { Button } from "@/components/ui/button";
import { envoyerFichier, messageErreur, telecharger } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { date } from "@/lib/format";
import { useRafraichir } from "@/lib/requetes";
import { cn } from "@/lib/utils";

type Ligne = { ligne: number; statut: "nouveau" | "existe" | "erreur"; donnees: Record<string, string>; erreurs: string[]; alertes: string[] };
type Analyse = {
  colonnes: { champ: string; libelle: string; entete: string }[]; lignes: Ligne[]; annee: string | null;
  classes_inconnues: string[]; resume: { nouveau: number; existe: number; erreur: number };
};
type Bilan = { eleves: number; parents: number; parents_existants: number; inscriptions: number; classes: number };

const LIENS: Record<string, string> = { pere: "père", mere: "mère", tuteur: "tuteur", autre: "autre" };

/** Import d'une liste d'élèves (Excel ou CSV) : aperçu ligne par ligne, puis création en une fois. */
export function ImportEleves() {
  const nav = useNavigate();
  const rafraichir = useRafraichir();
  const { peut } = useAuth();
  const entree = useRef<HTMLInputElement>(null);
  const [fichier, setFichier] = useState<File | null>(null);
  const [analyse, setAnalyse] = useState<Analyse | null>(null);
  const [filtre, setFiltre] = useState<"tout" | Ligne["statut"]>("tout");
  const [inscrire, setInscrire] = useState(true);
  const [creerClasses, setCreerClasses] = useState(false);
  const [envoi, setEnvoi] = useState(false);
  const [bilan, setBilan] = useState<Bilan | null>(null);
  const [survol, setSurvol] = useState(false);

  async function analyser(f: File) {
    setFichier(f); setAnalyse(null); setBilan(null); setEnvoi(true);
    try {
      const a = await envoyerFichier<Analyse>("/api/eleves/import", f);
      setAnalyse(a);
      setFiltre(a.resume.erreur ? "erreur" : "tout");
    } catch (e) {
      toast.error(messageErreur(e));
    } finally {
      setEnvoi(false);
    }
  }

  async function importer() {
    if (!fichier || !analyse) return;
    setEnvoi(true);
    try {
      const b = await envoyerFichier<Bilan>("/api/eleves/import", fichier, { confirmer: "1", inscrire: inscrire ? "1" : "0", creer_classes: creerClasses ? "1" : "0" });
      setBilan(b);
      rafraichir("eleves", "tableau-de-bord", "classes", "demarrage");
      toast.success(`${b.eleves} élèves importés`);
    } catch (e) {
      toast.error(messageErreur(e));
    } finally {
      setEnvoi(false);
    }
  }

  const lignes = useMemo(() => (analyse?.lignes ?? []).filter((l) => filtre === "tout" || l.statut === filtre), [analyse, filtre]);
  const parents = (d: Record<string, string>) => ["p1", "p2"].filter((p) => d[`${p}_telephone`])
    .map((p) => `${[d[`${p}_prenom`], d[`${p}_nom`]].filter(Boolean).join(" ")} (${LIENS[d[`${p}_lien`]] ?? "?"}) ${d[`${p}_telephone`]}`);

  if (bilan) {
    return (
      <div className="mx-auto max-w-xl space-y-6 py-6 text-center">
        <CheckCircle2 className="mx-auto size-14 text-emerald-600" />
        <h1 className="text-2xl font-semibold">Import terminé</h1>
        <ul className="space-y-1 text-muted-foreground">
          <li><b className="text-foreground">{bilan.eleves}</b> élèves créés, dont <b className="text-foreground">{bilan.inscriptions}</b> inscrits dans leur classe (frais calculés)</li>
          <li><b className="text-foreground">{bilan.parents}</b> parents créés{bilan.parents_existants ? `, ${bilan.parents_existants} rattachés à des fiches existantes (fratries)` : ""}</li>
          {bilan.classes ? <li><b className="text-foreground">{bilan.classes}</b> classes créées</li> : null}
        </ul>
        <div className="flex justify-center gap-2">
          <Button variant="secondary" onClick={() => { setBilan(null); setAnalyse(null); setFichier(null); }}>Importer un autre fichier</Button>
          <Button onClick={() => nav("/eleves")}>Voir les élèves</Button>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <Link to="/eleves" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"><ArrowLeft className="size-4" /> Élèves</Link>
      <EnTete titre="Importer des élèves" sousTitre="Depuis Excel ou CSV : élèves, parents et inscription dans la classe en une seule fois. Rien n'est enregistré avant votre confirmation."
        actions={<Button variant="secondary" onClick={() => telecharger("/api/eleves/import/modele", "modele-import-eleves.xlsx").catch((e) => toast.error(messageErreur(e)))}><Download /> Modèle Excel</Button>} />

      <label
        onDragOver={(e) => { e.preventDefault(); setSurvol(true); }} onDragLeave={() => setSurvol(false)}
        onDrop={(e) => { e.preventDefault(); setSurvol(false); const f = e.dataTransfer.files[0]; if (f) analyser(f); }}
        className={cn("flex cursor-pointer flex-col items-center gap-3 rounded-2xl border-2 border-dashed bg-card p-8 text-center transition-colors",
          survol ? "border-primary bg-primary-soft" : "border-border hover:border-primary/60")}>
        <input ref={entree} type="file" accept=".xlsx,.xlsm,.csv,.txt" className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (f) analyser(f); e.target.value = ""; }} />
        <span className="inline-flex size-14 items-center justify-center rounded-2xl bg-primary-soft text-primary"><FileSpreadsheet className="size-7" /></span>
        <div>
          <div className="font-semibold">{fichier ? fichier.name : "Déposez votre fichier ici ou cliquez pour le choisir"}</div>
          <div className="text-sm text-muted-foreground">Excel (.xlsx) ou CSV · colonnes reconnues automatiquement : Prénom, Nom, Sexe, Date de naissance, Classe, IEN, parent et téléphone…</div>
        </div>
        {envoi && !analyse ? <span className="text-sm text-primary">Analyse en cours…</span> : null}
      </label>

      {analyse ? (
        <>
          <div className="flex flex-wrap gap-1.5 text-xs">
            <span className="text-muted-foreground">Colonnes reconnues :</span>
            {analyse.colonnes.map((c) => <span key={c.champ} className="rounded-full bg-muted px-2 py-0.5" title={`« ${c.entete} »`}>{c.libelle}</span>)}
          </div>

          <div className="grid grid-cols-3 gap-3">
            {([["tout", "Toutes", analyse.lignes.length, "gris"], ["nouveau", "À importer", analyse.resume.nouveau, "vert"],
              ["existe", "Déjà dans l'école", analyse.resume.existe, "bleu"], ["erreur", "À corriger", analyse.resume.erreur, "rouge"]] as const)
              .filter(([k]) => k !== "tout").map(([k, l, n, ton]) => (
                <button key={k} onClick={() => setFiltre(filtre === k ? "tout" : k)}
                  className={cn("rounded-xl border bg-card p-3 text-left shadow-carte transition-colors", filtre === k && "border-primary ring-1 ring-primary/30")}>
                  <div className="text-2xl font-semibold tabular-nums">{n}</div>
                  <Pastille ton={ton}>{l}</Pastille>
                </button>
              ))}
          </div>

          <Section titre={`${lignes.length} ligne${lignes.length > 1 ? "s" : ""}${filtre !== "tout" ? " (filtrées)" : ""}`}
            action={filtre !== "tout" ? <button className="text-sm text-primary" onClick={() => setFiltre("tout")}>Tout afficher</button> : undefined}>
            <div className="max-h-[28rem] overflow-auto">
              <table className="w-full min-w-[760px] text-sm">
                <thead className="sticky top-0 bg-muted text-left text-xs uppercase tracking-wider text-muted-foreground">
                  <tr><th className="px-3 py-2">Ligne</th><th className="px-3 py-2">Élève</th><th className="px-3 py-2">Sexe</th><th className="px-3 py-2">Naissance</th>
                    <th className="px-3 py-2">Classe</th><th className="px-3 py-2">Parents</th><th className="px-3 py-2">État</th></tr>
                </thead>
                <tbody>
                  {lignes.map((l) => (
                    <tr key={l.ligne} className={cn("border-t align-top", l.statut === "erreur" && "bg-[#fdf3f3]")}>
                      <td className="px-3 py-2 tabular-nums text-muted-foreground">{l.ligne}</td>
                      <td className="px-3 py-2"><div className="font-medium">{l.donnees.prenom} {l.donnees.nom}</div>
                        {l.donnees.ien ? <div className="text-xs text-muted-foreground">IEN {l.donnees.ien}</div> : null}</td>
                      <td className="px-3 py-2">{l.donnees.sexe}</td>
                      <td className="px-3 py-2">{l.donnees.date_naissance ? date(l.donnees.date_naissance) : "—"}</td>
                      <td className="px-3 py-2">{l.donnees.classe || "—"}</td>
                      <td className="px-3 py-2 text-xs">{parents(l.donnees).map((p) => <div key={p}>{p}</div>)}</td>
                      <td className="px-3 py-2">
                        {l.statut === "nouveau" ? <Pastille ton="vert">À importer</Pastille> : l.statut === "existe" ? <Pastille ton="bleu">Déjà là</Pastille> : <Pastille ton="rouge">À corriger</Pastille>}
                        {l.erreurs.map((m) => <div key={m} className="mt-1 flex gap-1 text-xs text-[#a32b2b]"><XCircle className="mt-0.5 size-3 shrink-0" />{m}</div>)}
                        {l.alertes.map((m) => <div key={m} className="mt-1 flex gap-1 text-xs text-[#7a5600]"><TriangleAlert className="mt-0.5 size-3 shrink-0" />{m}</div>)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Section>

          <div className="flex flex-col gap-3 rounded-xl border bg-card p-4 shadow-carte sm:flex-row sm:items-center">
            <div className="flex-1 space-y-2 text-sm">
              <label className="flex items-center gap-2"><input type="checkbox" checked={inscrire} onChange={(e) => setInscrire(e.target.checked)} />
                Inscrire chaque élève dans sa classe {analyse.annee ? `(année ${analyse.annee})` : ""} et calculer ses frais</label>
              {analyse.classes_inconnues.length && peut("scolarite.parametrer") ? (
                <label className="flex items-center gap-2"><input type="checkbox" checked={creerClasses} onChange={(e) => setCreerClasses(e.target.checked)} />
                  Créer les classes inconnues : {analyse.classes_inconnues.join(", ")}</label>
              ) : null}
              {analyse.resume.erreur ? <p className="text-xs text-muted-foreground">Les {analyse.resume.erreur} lignes à corriger seront ignorées : corrigez-les dans le fichier puis réimportez-le (les élèves déjà importés sont reconnus).</p> : null}
            </div>
            <Button variant="secondary" onClick={() => fichier && analyser(fichier)} disabled={envoi}><RefreshCw /> Réanalyser</Button>
            <Button size="lg" onClick={importer} disabled={envoi || !analyse.resume.nouveau}><Upload /> Importer {analyse.resume.nouveau} élève{analyse.resume.nouveau > 1 ? "s" : ""}</Button>
          </div>
        </>
      ) : null}
    </div>
  );
}
