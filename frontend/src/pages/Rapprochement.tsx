import { useState } from "react";
import { Link } from "react-router-dom";
import { CheckCircle2, FileSpreadsheet, Upload } from "lucide-react";
import { toast } from "sonner";
import { Choix, EnTete, Indicateur, Liste, Pastille, Section } from "@/components/design";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { envoyerFichier, messageErreur, post } from "@/lib/api";
import { fcfa } from "@/lib/format";
import { useRafraichir } from "@/lib/requetes";

type Candidat = { inscription: number; eleve: string; classe: string; reste: number };
type Ligne = {
  ligne: number; montant: number; telephone: string; reference: string; date: string; nom: string;
  statut: "propose" | "choix" | "trop" | "inconnu" | "deja"; inscription: number | null; candidats: Candidat[];
};
type Analyse = { lignes: Ligne[]; bilan: Record<string, number>; a_encaisser: number };
type Resultat = { encaisses: { ligne: number; numero_recu: string; paiement: number }[]; ignores: number; erreurs: { ligne: number; erreur: string }[] };

const STATUTS: Record<Ligne["statut"], [string, "vert" | "or" | "rouge" | "gris" | "bleu"]> = {
  propose: ["Reconnu", "vert"], choix: ["Plusieurs enfants", "bleu"], trop: ["Plus que le reste dû", "or"],
  inconnu: ["Numéro inconnu", "rouge"], deja: ["Déjà encaissé", "gris"],
};

/** Rapproche un relevé Wave / Orange Money des parents connus et émet les reçus en une fois. */
export function Rapprochement() {
  const rafraichir = useRafraichir();
  const [moyen, setMoyen] = useState("wave");
  const [analyse, setAnalyse] = useState<Analyse | null>(null);
  const [choix, setChoix] = useState<Record<number, { inscription: number | null; garder: boolean }>>({});
  const [resultat, setResultat] = useState<Resultat | null>(null);
  const [occupe, setOccupe] = useState(false);

  async function envoyer(f: File | undefined) {
    if (!f) return;
    setOccupe(true);
    setResultat(null);
    try {
      const a = await envoyerFichier<Analyse>("/api/rapprochement", f);
      setAnalyse(a);
      setChoix(Object.fromEntries(a.lignes.map((l) => [l.ligne, { inscription: l.inscription, garder: l.statut === "propose" }])));
    } catch (e) {
      toast.error(messageErreur(e));
    } finally {
      setOccupe(false);
    }
  }

  const retenues = analyse?.lignes.filter((l) => choix[l.ligne]?.garder && choix[l.ligne]?.inscription) ?? [];
  const total = retenues.reduce((s, l) => s + Math.min(l.montant, l.candidats.find((c) => c.inscription === choix[l.ligne].inscription)?.reste ?? l.montant), 0);

  async function encaisser() {
    setOccupe(true);
    try {
      const lignes = retenues.map((l) => {
        const c = l.candidats.find((x) => x.inscription === choix[l.ligne].inscription);
        return { ligne: l.ligne, inscription: choix[l.ligne].inscription, reference: l.reference, montant: Math.min(l.montant, c?.reste ?? l.montant) };
      });
      const r = await post<Resultat>("/api/rapprochement", { moyen, lignes });
      setResultat(r);
      setAnalyse(null);
      rafraichir("impayes", "caisse", "situation", "paiements", "tableau-de-bord");
      toast.success(`${r.encaisses.length} reçu${r.encaisses.length > 1 ? "s" : ""} émis`);
    } catch (e) {
      toast.error(messageErreur(e));
    } finally {
      setOccupe(false);
    }
  }

  return (
    <div className="space-y-6">
      <EnTete titre="Rapprochement des relevés"
        sousTitre="Envoyez le relevé de votre compte Wave ou Orange Money : chaque paiement est reconnu par le numéro du parent." />

      <Section titre="1. Le relevé">
        <div className="flex flex-col gap-3 p-4 sm:flex-row sm:items-end">
          <label className="flex-1 text-sm">
            <span className="mb-1 block font-medium">Opérateur</span>
            <Choix value={moyen} onChange={(e) => setMoyen(e.target.value)}>
              <option value="wave">Wave</option>
              <option value="orange_money">Orange Money</option>
              <option value="free_money">Free Money</option>
            </Choix>
          </label>
          <Button asChild disabled={occupe} className="sm:w-64">
            <label className="cursor-pointer">
              <Upload /> {occupe ? "Lecture…" : "Choisir le relevé (Excel ou CSV)"}
              <input type="file" accept=".xlsx,.csv,.txt" className="hidden" onChange={(e) => { envoyer(e.target.files?.[0]); e.target.value = ""; }} />
            </label>
          </Button>
        </div>
        <p className="border-t px-4 py-3 text-xs text-muted-foreground">
          Colonnes reconnues : montant, numéro du payeur, référence de la transaction, date, nom. Les débits sont ignorés et une transaction déjà encaissée n'est jamais comptée deux fois.
        </p>
      </Section>

      {resultat && (
        <Section titre="Résultat">
          <div className="space-y-2 p-4 text-sm">
            <p className="flex items-center gap-2 font-medium text-emerald-700"><CheckCircle2 className="size-4" /> {resultat.encaisses.length} paiement(s) encaissé(s), reçus envoyés aux parents.</p>
            {resultat.ignores > 0 && <p className="text-muted-foreground">{resultat.ignores} déjà encaissé(s) : ignoré(s).</p>}
            {resultat.erreurs.map((e) => <p key={e.ligne} className="text-destructive">Ligne {e.ligne} : {e.erreur}</p>)}
            <div className="flex flex-wrap gap-2 pt-2">
              {resultat.encaisses.map((p) => <Link key={p.paiement} to={`/recus/${p.paiement}`} className="text-primary underline">{p.numero_recu}</Link>)}
            </div>
          </div>
        </Section>
      )}

      {analyse && (
        <>
          <div className="grid gap-3 sm:grid-cols-4">
            <Indicateur icone={CheckCircle2} valeur={String(analyse.bilan.propose ?? 0)} libelle="reconnus" ton="vert" />
            <Indicateur icone={FileSpreadsheet} valeur={String((analyse.bilan.choix ?? 0) + (analyse.bilan.trop ?? 0))} libelle="à vérifier" ton="or" />
            <Indicateur icone={FileSpreadsheet} valeur={String(analyse.bilan.inconnu ?? 0)} libelle="numéros inconnus" ton="rose" />
            <Indicateur icone={FileSpreadsheet} valeur={String(analyse.bilan.deja ?? 0)} libelle="déjà encaissés" ton="bleu" />
          </div>
          <Section titre="2. Vérifier et valider"
            action={<Button onClick={encaisser} disabled={occupe || !retenues.length}>Encaisser {retenues.length} · {fcfa(total)}</Button>}>
            <Liste className="rounded-none border-0">
              {analyse.lignes.map((l) => {
                const c = choix[l.ligne];
                const [libelle, ton] = STATUTS[l.statut];
                const modifiable = l.statut !== "deja" && l.candidats.length > 0;
                return (
                  <div key={l.ligne} className="flex flex-wrap items-center gap-3 px-4 py-3">
                    <Checkbox checked={!!c?.garder} disabled={!modifiable}
                      onCheckedChange={(v) => setChoix({ ...choix, [l.ligne]: { ...c, garder: !!v } })} aria-label={`Ligne ${l.ligne}`} />
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-semibold chiffres">{fcfa(l.montant)}</span>
                        <Pastille ton={ton}>{libelle}</Pastille>
                      </div>
                      <div className="text-xs text-muted-foreground">{l.date} · {l.nom || l.telephone} · {l.reference || `ligne ${l.ligne}`}</div>
                    </div>
                    {l.candidats.length > 1 ? (
                      <Choix value={c?.inscription ?? ""} className="w-full sm:w-64"
                        onChange={(e) => setChoix({ ...choix, [l.ligne]: { inscription: Number(e.target.value) || null, garder: !!e.target.value } })}>
                        <option value="">Choisir l'enfant…</option>
                        {l.candidats.map((x) => <option key={x.inscription} value={x.inscription}>{x.eleve} ({x.classe}) · reste {fcfa(x.reste)}</option>)}
                      </Choix>
                    ) : l.candidats[0] ? (
                      <span className="text-sm">{l.candidats[0].eleve} <span className="text-muted-foreground">· {l.candidats[0].classe} · reste {fcfa(l.candidats[0].reste)}</span></span>
                    ) : null}
                  </div>
                );
              })}
            </Liste>
          </Section>
        </>
      )}
    </div>
  );
}
