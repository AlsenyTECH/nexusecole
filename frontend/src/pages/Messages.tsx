import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCheck, MessageCircle, RotateCw, Send, Settings2 } from "lucide-react";
import { toast } from "sonner";
import { Choix, EnTete, Liste, Pastille, Section, Squelette } from "@/components/design";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { api, messageErreur, patch, post, type Page } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { dateHeure } from "@/lib/format";

type Message = {
  id: number; type: string; canal: string; telephone: string; destinataire: string; texte: string; eleve_nom: string;
  statut: "en_attente" | "envoye" | "simule" | "echec"; erreur: string; cree_le: string; envoye_le: string | null; lien_whatsapp: string;
};
type Reglages = {
  envoi_recu: boolean; envoi_absence: boolean; envoi_evaluation: boolean; envoi_sortie: boolean; envoi_infirmerie: boolean;
  envoi_discipline: boolean; delai_escalade: number; canal: string; signature: string;
  fournisseurs: Record<string, boolean>;
};

const TYPES: Record<string, string> = { recu: "Reçu", absence: "Absence", relance: "Relance", evaluation: "Évaluation", annonce: "Annonce",
  sortie: "Sortie", sante: "Infirmerie", discipline: "Vie scolaire", transport: "Transport" };
const STATUTS: Record<Message["statut"], [string, "vert" | "rouge" | "or" | "gris"]> = {
  envoye: ["Envoyé", "vert"], simule: ["À envoyer", "or"], en_attente: ["En attente", "gris"], echec: ["Échec", "rouge"],
};

/** Boîte d'envoi des messages WhatsApp / SMS aux familles (reçus, absences, relances) et réglages des envois automatiques. */
export function Messages() {
  const { peut } = useAuth();
  const qc = useQueryClient();
  const [type, setType] = useState("");
  const [statut, setStatut] = useState("");
  const [q, setQ] = useState("");
  const { data, isLoading } = useQuery({
    queryKey: ["messages", type, statut, q],
    queryFn: () => api<Page<Message>>(`/api/messages?page_size=100&type=${type}&statut=${statut}&q=${encodeURIComponent(q)}`),
  });
  const { data: reglages } = useQuery({ queryKey: ["reglages-messages"], queryFn: () => api<Reglages>("/api/messages/reglages") });
  const action = useMutation({
    mutationFn: ({ id, a }: { id: number; a: string }) => post<Message>(`/api/messages/${id}/action`, { action: a }),
    onSuccess: (m) => {
      qc.invalidateQueries({ queryKey: ["messages"] });
      toast.success(m.statut === "envoye" ? "Message envoyé" : m.erreur || "Toujours pas envoyé");
    },
    onError: (e) => toast.error(messageErreur(e)),
  });
  const regler = useMutation({
    mutationFn: (d: Partial<Reglages>) => patch<Reglages>("/api/messages/reglages", d),
    onSuccess: (r) => qc.setQueryData(["reglages-messages"], r),
    onError: (e) => toast.error(messageErreur(e)),
  });
  const automatique = reglages && Object.values(reglages.fournisseurs).some(Boolean);
  const aEnvoyer = data?.results.filter((m) => m.statut === "simule" || m.statut === "echec").length ?? 0;

  /** Sans fournisseur : WhatsApp s'ouvre avec le message prêt, puis on le marque comme envoyé. */
  function ouvrirWhatsApp(m: Message) {
    window.open(m.lien_whatsapp, "_blank", "noopener");
    action.mutate({ id: m.id, a: "marquer_envoye" });
  }

  return (
    <div className="space-y-6">
      <EnTete titre="Messages aux familles"
        sousTitre={automatique ? "Les reçus, absences et relances partent automatiquement par WhatsApp / SMS."
          : `Mode manuel : ${aEnvoyer} message${aEnvoyer > 1 ? "s" : ""} prêt${aEnvoyer > 1 ? "s" : ""} à envoyer en un clic depuis WhatsApp.`} />

      {reglages && peut("utilisateurs.gerer") && (
        <Section titre="Envois automatiques" action={<Settings2 className="size-4 text-muted-foreground" />}>
          <div className="grid gap-4 p-4 sm:grid-cols-2">
            {([["envoi_recu", "Reçu de paiement", "Dès qu'un paiement est encaissé (caisse, Wave, relevé)"],
               ["envoi_absence", "Absence ou retard", "Le jour même, à la fin de l'appel"],
               ["envoi_evaluation", "Devoirs et compositions", "Rappel aux familles des évaluations à venir"],
               ["envoi_sortie", "Sortie de l'école", "« Remis à … à 17 h 42 », dès que l'enfant quitte l'école"],
               ["envoi_infirmerie", "Infirmerie", "À chaque passage, sans le motif médical dans le message"],
               ["envoi_discipline", "Incidents et mérites", "Quand un fait est enregistré pour l'élève"]] as const).map(([cle, titre, aide]) => (
              <label key={cle} className="flex items-start justify-between gap-3 rounded-xl border p-3">
                <span><span className="block font-medium">{titre}</span><span className="text-xs text-muted-foreground">{aide}</span></span>
                <Switch checked={reglages[cle]} onCheckedChange={(v) => regler.mutate({ [cle]: v })} />
              </label>
            ))}
            <label className="rounded-xl border p-3">
              <span className="mb-1 block font-medium">Signature</span>
              <Input defaultValue={reglages.signature} placeholder="Le nom de l'école par défaut"
                onBlur={(e) => e.target.value !== reglages.signature && regler.mutate({ signature: e.target.value })} />
            </label>
          </div>
          <p className="border-t px-4 py-3 text-xs text-muted-foreground">
            Envoi automatique : {Object.entries(reglages.fournisseurs).map(([k, v]) => `${k === "whatsapp" ? "WhatsApp Business" : "SMS"} ${v ? "✓ configuré" : "non configuré"}`).join(" · ")}.
            {!automatique && " Sans configuration, chaque message est préparé ici et s'envoie depuis votre WhatsApp en un clic (gratuit)."}
          </p>
        </Section>
      )}

      <div className="flex flex-wrap gap-2">
        <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Rechercher un élève, un parent, un numéro…" className="w-full sm:w-72" />
        <Choix value={type} onChange={(e) => setType(e.target.value)} className="w-40">
          <option value="">Tous les types</option>
          {Object.entries(TYPES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </Choix>
        <Choix value={statut} onChange={(e) => setStatut(e.target.value)} className="w-40">
          <option value="">Tous les statuts</option>
          {Object.entries(STATUTS).map(([k, [v]]) => <option key={k} value={k}>{v}</option>)}
        </Choix>
      </div>

      {isLoading ? <Squelette /> : data?.results.length ? (
        <Liste>
          {data.results.map((m) => {
            const [libelle, ton] = STATUTS[m.statut];
            return (
              <div key={m.id} className="flex flex-col gap-2 px-4 py-3 sm:flex-row sm:items-start">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">{m.destinataire || m.telephone}</span>
                    <Pastille ton="bleu">{TYPES[m.type] ?? m.type}</Pastille>
                    <Pastille ton={ton}>{libelle}</Pastille>
                    <span className="text-xs text-muted-foreground">{m.eleve_nom} · {dateHeure(m.cree_le)}</span>
                  </div>
                  <p className="mt-1 line-clamp-3 whitespace-pre-line text-sm text-muted-foreground">{m.texte}</p>
                  {m.erreur && <p className="mt-1 text-xs text-destructive">{m.erreur}</p>}
                </div>
                {m.statut !== "envoye" && (
                  <div className="flex shrink-0 gap-2">
                    <Button size="sm" className="bg-[#1fa855] text-white hover:bg-[#1a9149]" onClick={() => ouvrirWhatsApp(m)}>
                      <MessageCircle /> WhatsApp
                    </Button>
                    {automatique && (
                      <Button size="sm" variant="outline" onClick={() => action.mutate({ id: m.id, a: "renvoyer" })} disabled={action.isPending}>
                        <RotateCw /> Renvoyer
                      </Button>
                    )}
                  </div>
                )}
                {m.statut === "envoye" && <CheckCheck className="size-4 shrink-0 text-emerald-600" aria-label="Envoyé" />}
              </div>
            );
          })}
        </Liste>
      ) : <EmptyState icon={Send} title="Aucun message" description="Les reçus, absences et relances apparaîtront ici." />}
    </div>
  );
}
