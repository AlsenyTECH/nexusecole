import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Banknote, Wallet } from "lucide-react";
import { EnTete, Indicateur, Liste, Pastille, Section } from "@/components/design";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { ouvrirDocument } from "@/lib/utils";
import { api, type Page } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { aujourdhui, dateHeure, fcfa, MOYENS } from "@/lib/format";
import type { Config, Paiement } from "@/lib/types";
import { Annulation } from "./EleveDetail";
import { Guichet } from "./guichet/Guichet";

type CaisseJour = {
  date: string; total: number; nombre: number;
  par_moyen: { moyen: string; total: number; nombre: number }[];
  par_caissier: { caissier: string; total: number; nombre: number }[];
  annules: Paiement[];
  recus: { premier: string | null; dernier: string | null };
};

/** Le guichet (chercher l'élève, encaisser, remettre le reçu), puis la caisse du jour pour qui a le droit de la voir. */
export function Caisse({ config }: { config: Config }) {
  const { peut } = useAuth();
  return (
    <div className="space-y-6 md:space-y-7">
      <EnTete titre="Guichet" sousTitre="Cherchez l'élève, cochez ce que la famille règle, encaissez, remettez le reçu." />
      {peut("frais.encaisser") ? <Guichet carte={config.modules.includes("carte")} /> : null}
      {peut("frais.rapports") ? <CaisseDuJour /> : null}
    </div>
  );
}

function CaisseDuJour() {
  const { peut } = useAuth();
  const [jour, setJour] = useState(aujourdhui());
  const [aAnnuler, setAAnnuler] = useState<Paiement | null>(null);
  const { data: c } = useQuery({ queryKey: ["caisse", jour], queryFn: () => api<CaisseJour>(`/api/finances/caisse?date=${jour}`) });
  const { data: paiements } = useQuery({
    queryKey: ["paiements", "jour", jour],
    queryFn: async () => (await api<Page<Paiement>>("/api/paiements")).results.filter((p) => p.encaisse_le.slice(0, 10) === jour),
  });

  return (
    <Section titre="Caisse du jour" action={<Input type="date" value={jour} onChange={(e) => setJour(e.target.value)} className="h-9 w-auto" />}>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Indicateur icone={Wallet} valeur={fcfa(c?.total)} libelle={`${c?.nombre ?? 0} paiement${(c?.nombre ?? 0) > 1 ? "s" : ""}`} />
        {c?.par_moyen.map((m) => (
          <Indicateur key={m.moyen} icone={Banknote} valeur={fcfa(m.total)} libelle={MOYENS[m.moyen] ?? m.moyen} ton={m.moyen === "especes" ? "or" : "bleu"} detail={`${m.nombre} paiement${m.nombre > 1 ? "s" : ""}`} />
        ))}
      </div>
      {c && c.recus.premier ? (
        <p className="text-sm text-muted-foreground">
          Reçus du {c.recus.premier} au {c.recus.dernier}
          {c.par_caissier.length ? ` · ${c.par_caissier.map((x) => `${x.caissier} : ${fcfa(x.total)}`).join(" · ")}` : ""}
        </p>
      ) : null}
      {paiements?.length ? (
        <Liste>
          {paiements.map((p) => (
            <div key={p.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium">{p.eleve}</div>
                <div className="text-xs text-muted-foreground">{p.numero_recu} · {dateHeure(p.encaisse_le)} · {MOYENS[p.moyen]} · {p.encaisse_par_nom}</div>
              </div>
              {p.annule ? <Pastille ton="rouge">Annulé</Pastille> : p.annulation_demandee_le ? <Pastille ton="or">Annulation demandée</Pastille> : null}
              <span className={p.annule ? "font-semibold text-muted-foreground line-through chiffres" : "font-semibold chiffres"}>{fcfa(p.montant)}</span>
              <Button variant="ghost" size="sm" onClick={() => ouvrirDocument(`/recus/${p.id}`)}>Reçu</Button>
              {!p.annule && (peut("frais.annuler") || peut("frais.encaisser")) ? <Button variant="ghost" size="sm" className="text-destructive" onClick={() => setAAnnuler(p)}>Annuler</Button> : null}
            </div>
          ))}
        </Liste>
      ) : <EmptyState icon={Wallet} title="Aucun encaissement ce jour-là" />}
      <Annulation paiement={aAnnuler} fermer={() => setAAnnuler(null)} />
    </Section>
  );
}
