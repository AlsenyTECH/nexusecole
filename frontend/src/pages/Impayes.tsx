import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { CalendarClock, CheckCircle2, MessageCircle, Send } from "lucide-react";
import { toast } from "sonner";
import { Avatar, Choix, EnTete, Liste, Pastille } from "@/components/design";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { api, messageErreur, post } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { date, fcfa } from "@/lib/format";
import { lienWhatsApp, useAnneeActive, useClasses } from "@/lib/requetes";

type Ligne = {
  inscription: number; eleve_id: number; eleve: string; classe: string; telephone_parent: string; montant: number; echeances: number;
  depuis: string; score: number; niveau: "eleve" | "moyen" | "faible"; signaux: string[]; action: string; relances: number;
  derniere_relance: string | null; relancer_maintenant: boolean;
};
type Moment = { favorable: boolean; raison: string; prochain: string; fete: string | null };
type Reponse = {
  total: number; eleves: Ligne[]; moment: Moment; a_relancer: number[];
  repartition: Record<Ligne["niveau"], { nombre: number; montant: number }>;
};
const NIVEAUX = { eleve: ["Risque élevé", "rouge"], moyen: ["À suivre", "or"], faible: ["Simple retard", "vert"] } as const;

export function Impayes() {
  const [classe, setClasse] = useState("");
  const { annee } = useAnneeActive();
  const { peut } = useAuth();
  const naviguer = useNavigate();
  const [relance, setRelance] = useState(false);
  const { data: classes = [] } = useClasses(annee?.id);
  const { data } = useQuery({
    queryKey: ["impayes", classe],
    queryFn: () => api<Reponse>(`/api/finances/recouvrement${classe ? `?classe=${classe}` : ""}`),
  });

  /** Prépare (ou envoie, si WhatsApp Business est configuré) un message personnalisé à chaque famille. */
  async function relancerTous() {
    if (!data?.a_relancer.length) return;
    setRelance(true);
    try {
      const r = await post<{ messages: number; ignores: number; mode: string }>("/api/messages/relances",
        { inscriptions: data.a_relancer });
      toast.success(`${r.messages} relance${r.messages > 1 ? "s" : ""} ${r.mode === "automatique" ? "envoyée(s)" : "prête(s) dans la boîte d'envoi"}`
        + (r.ignores ? ` · ${r.ignores} sans téléphone ou déjà relancée(s) aujourd'hui` : ""),
        { action: { label: "Voir", onClick: () => naviguer("/messages") } });
    } catch (e) {
      toast.error(messageErreur(e));
    } finally {
      setRelance(false);
    }
  }

  return (
    <div className="space-y-6">
      <EnTete titre="Impayés et recouvrement" sousTitre={data ? `${fcfa(data.total)} échus et non réglés · ${data.eleves.length} élève${data.eleves.length > 1 ? "s" : ""}` : undefined}
        actions={<>
          <Choix value={classe} onChange={(e) => setClasse(e.target.value)} className="w-52">
            <option value="">Toutes les classes</option>
            {classes.map((c) => <option key={c.id} value={c.id}>{c.nom}</option>)}
          </Choix>
          {peut("messages.envoyer") && !!data?.a_relancer.length && (
            <Button onClick={relancerTous} disabled={relance}><Send /> Relancer les {data.a_relancer.length} familles conseillées</Button>
          )}
        </>} />
      {data?.eleves.length ? (
        <div className={`flex items-start gap-3 rounded-xl border px-4 py-3 text-sm ${data.moment.favorable ? "border-primary/30 bg-primary/5" : "border-or/40 bg-or-soft text-[#5c4100]"}`}>
          <CalendarClock className="mt-0.5 size-4 shrink-0" />
          <div>
            <div className="font-semibold">{data.moment.favorable ? "C'est le bon moment pour relancer" : `Mieux vaut attendre le ${date(data.moment.prochain, { day: "numeric", month: "long" })}`}</div>
            <div className="text-xs opacity-90">{data.moment.raison} Les dossiers à risque élevé, eux, se traitent sans attendre, de vive voix.</div>
          </div>
        </div>
      ) : null}
      {data?.eleves.length ? (
        <div className="grid gap-3 sm:grid-cols-3">
          {(["eleve", "moyen", "faible"] as const).map((n) => (
            <div key={n} className="rounded-xl border border-border/80 bg-card px-4 py-3 shadow-carte">
              <Pastille ton={NIVEAUX[n][1]}>{NIVEAUX[n][0]}</Pastille>
              <div className="mt-2 text-lg font-semibold chiffres">{fcfa(data.repartition[n].montant)}</div>
              <div className="text-xs text-muted-foreground">{data.repartition[n].nombre} famille{data.repartition[n].nombre > 1 ? "s" : ""}</div>
            </div>
          ))}
        </div>
      ) : null}
      {data?.eleves.length ? (
        <Liste>
          {data.eleves.map((l) => {
            const [prenom, nom] = l.eleve.split(" ");
            const lien = lienWhatsApp(l.telephone_parent,
              `Bonjour, sauf erreur de notre part, ${l.eleve.replace(/\s*\(.*\)$/, "")} (${l.classe}) a ${fcfa(l.montant)} de frais de scolarité échus. Merci de passer à la caisse ou de régler par Wave / Orange Money.`);
            return (
              <div key={l.inscription} className="flex flex-wrap items-center gap-3 px-4 py-3">
                <Avatar prenom={prenom} nom={nom} />
                <Link to={`/eleves/${l.eleve_id}`} className="min-w-0 flex-1">
                  <div className="truncate font-medium">{l.eleve}</div>
                  <div className="text-xs text-muted-foreground">{l.classe} · {l.signaux.join(" · ")}</div>
                  <div className="mt-0.5 text-xs font-medium text-foreground/80">→ {l.action}</div>
                </Link>
                <Pastille ton={NIVEAUX[l.niveau][1]}>{NIVEAUX[l.niveau][0]} · {l.score}</Pastille>
                <span className="font-semibold text-destructive chiffres">{fcfa(l.montant)}</span>
                {lien ? (
                  <Button asChild size="sm" className="bg-[#1fa855] text-white hover:bg-[#1a9149]">
                    <a href={lien} target="_blank" rel="noreferrer"><MessageCircle /> Relancer</a>
                  </Button>
                ) : <span className="text-xs text-muted-foreground">pas de téléphone</span>}
              </div>
            );
          })}
        </Liste>
      ) : data ? <EmptyState icon={CheckCircle2} title="Aucun impayé" description="Toutes les échéances échues sont réglées." /> : null}
    </div>
  );
}
