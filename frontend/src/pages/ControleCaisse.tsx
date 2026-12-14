import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, FileWarning, Hourglass, ShieldCheck, Undo2 } from "lucide-react";
import { Champ, EnTete, Indicateur, Liste, Pastille, Section } from "@/components/design";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { api, type Page } from "@/lib/api";
import { aujourdhui, dateHeure, fcfa, MOYENS } from "@/lib/format";
import type { Paiement } from "@/lib/types";
import { Annulation } from "./EleveDetail";

type Ligne = {
  caissier: string; encaissements: number; total: number; annules: number; montant_annule: number; demandes: number;
  hors_horaires: number; clotures: number; ecart_cumule: number; manque: number; taux_annulation: number; alertes: string[];
};
type Anomalies = { caissiers: Ligne[]; recus_manquants: string[]; annulations_en_attente: number };
type Cloture = { id: number; caissier: string; le: string; declare: number; attendu: number; ecart: number; nombre_operations: number; observation: string };

/** Contrôle interne de la caisse : annulations à valider, clôtures et écarts, signaux d'alerte par caissier. */
export function ControleCaisse() {
  const [du, setDu] = useState(() => { const d = new Date(); d.setDate(d.getDate() - 30); return d.toISOString().slice(0, 10); });
  const [au, setAu] = useState(aujourdhui());
  const [aValider, setAValider] = useState<Paiement | null>(null);
  const { data: a } = useQuery({ queryKey: ["controle-caisse", "anomalies", du, au], queryFn: () => api<Anomalies>(`/api/finances/anomalies?du=${du}&au=${au}`) });
  const { data: clotures } = useQuery({ queryKey: ["controle-caisse", "clotures"], queryFn: () => api<Cloture[]>("/api/finances/clotures") });
  const { data: demandes } = useQuery({
    queryKey: ["controle-caisse", "paiements", "demandes"],
    queryFn: async () => { const r = await api<Page<Paiement> | Paiement[]>("/api/paiements?annulation_demandee=1"); return Array.isArray(r) ? r : r.results; },
  });
  const alertes = a?.caissiers.reduce((t, c) => t + c.alertes.length, 0) ?? 0;

  return (
    <div className="space-y-7">
      <EnTete titre="Contrôle des caisses" sousTitre="Annulations à deux signatures, clôtures à l'aveugle et signaux d'alerte. Un signal invite à vérifier, il n'accuse personne." />
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Indicateur icone={Hourglass} valeur={a?.annulations_en_attente ?? "–"} libelle="annulations à valider" ton="or" />
        <Indicateur icone={AlertTriangle} valeur={alertes} libelle="signaux sur la période" ton={alertes ? "rose" : "vert"} />
        <Indicateur icone={FileWarning} valeur={a?.recus_manquants.length ?? "–"} libelle="numéros de reçus manquants" ton={a?.recus_manquants.length ? "rose" : "vert"} />
        <Indicateur icone={ShieldCheck} valeur={clotures?.length ?? "–"} libelle="clôtures enregistrées" ton="bleu" />
      </div>

      <Section titre="Annulations à valider">
        {demandes?.length ? (
          <Liste>
            {demandes.map((p) => (
              <div key={p.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
                <div className="min-w-0 flex-1">
                  <div className="truncate font-medium">{p.eleve} · {fcfa(p.montant)}</div>
                  <div className="text-xs text-muted-foreground">
                    {p.numero_recu} · {MOYENS[p.moyen]} · encaissé par {p.encaisse_par_nom} · demandé par {p.annulation_demandee_par_nom} : « {p.motif_annulation} »
                  </div>
                </div>
                <Button size="sm" variant="destructive" disabled={p.par_moi?.encaisse || p.par_moi?.demande} onClick={() => setAValider(p)}>
                  <Undo2 /> {p.par_moi?.encaisse || p.par_moi?.demande ? "Une autre personne doit valider" : "Valider l'annulation"}
                </Button>
              </div>
            ))}
          </Liste>
        ) : <EmptyState icon={ShieldCheck} title="Aucune annulation en attente" />}
      </Section>

      <Section titre="Signaux par caissier" action={
        <div className="flex gap-2"><Champ label="Du"><Input type="date" value={du} onChange={(e) => setDu(e.target.value)} className="h-9" /></Champ>
          <Champ label="Au"><Input type="date" value={au} onChange={(e) => setAu(e.target.value)} className="h-9" /></Champ></div>}>
        {a?.caissiers.length ? (
          <Liste>
            {a.caissiers.map((c) => (
              <div key={c.caissier} className="space-y-1.5 px-4 py-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-medium">{c.caissier}</span>
                  <span className="text-sm text-muted-foreground chiffres">
                    {c.encaissements} encaissements · {fcfa(c.total)} · {c.annules} annulés ({c.taux_annulation} %) · {c.clotures} clôtures · écart {fcfa(c.ecart_cumule)}
                  </span>
                </div>
                {c.alertes.length ? <div className="flex flex-wrap gap-1.5">{c.alertes.map((x) => <Pastille key={x} ton="rouge">{x}</Pastille>)}</div>
                  : <Pastille ton="vert">Rien à signaler</Pastille>}
              </div>
            ))}
          </Liste>
        ) : <EmptyState icon={ShieldCheck} title="Aucune opération de caisse sur la période" />}
        {a?.recus_manquants.length ? (
          <p className="rounded-xl border border-destructive/40 bg-[#fbe6e6] p-3 text-sm text-[#a32b2b]">
            Numéros de reçus absents de la base (suppression directe ?) : {a.recus_manquants.join(", ")}
          </p>
        ) : null}
      </Section>

      <Section titre="Clôtures de caisse">
        {clotures?.length ? (
          <Liste>
            {clotures.map((c) => (
              <div key={c.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
                <div className="min-w-0 flex-1">
                  <div className="font-medium">{c.caissier}</div>
                  <div className="text-xs text-muted-foreground">{dateHeure(c.le)} · {c.nombre_operations} opérations en espèces{c.observation ? ` · ${c.observation}` : ""}</div>
                </div>
                <span className="text-sm chiffres">compté {fcfa(c.declare)} / attendu {fcfa(c.attendu)}</span>
                <Pastille ton={c.ecart === 0 ? "vert" : c.ecart < 0 ? "rouge" : "or"}>{c.ecart === 0 ? "Juste" : `${c.ecart > 0 ? "+" : ""}${fcfa(c.ecart)}`}</Pastille>
              </div>
            ))}
          </Liste>
        ) : <EmptyState icon={ShieldCheck} title="Aucune clôture pour l'instant" />}
      </Section>
      <Annulation paiement={aValider} fermer={() => setAValider(null)} />
    </div>
  );
}
