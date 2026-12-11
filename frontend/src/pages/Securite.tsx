import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Download, FileLock2, History, ShieldCheck } from "lucide-react";
import { toast } from "sonner";
import { Choix, EnTete, Liste, Pastille, Section, Squelette } from "@/components/design";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, messageErreur, telecharger, type Page } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { dateHeure } from "@/lib/format";

type Entree = { id: number; quand: string; utilisateur_nom: string; identifiant: string; action: string; objet: string; details: Record<string, unknown>; ip: string | null };

const LIBELLES: Record<string, [string, "vert" | "rouge" | "or" | "bleu" | "gris"]> = {
  "connexion.reussie": ["Connexion", "vert"],
  "connexion.echec": ["Échec de connexion", "rouge"],
  "connexion.echec_2fa": ["Code 2FA incorrect", "rouge"],
  "connexion.refusee_compte_bloque": ["Compte bloqué", "rouge"],
  "paiement.annule": ["Paiement annulé", "or"],
  "inscription.reduction": ["Réduction accordée", "or"],
  "compte.modifie": ["Compte modifié", "bleu"],
  "role.modifie": ["Droits modifiés", "bleu"],
  "2fa.activee": ["2FA activée", "vert"],
  "2fa.desactivee": ["2FA désactivée", "or"],
  "2fa.nouveaux_codes": ["Codes de secours", "bleu"],
  "mot_de_passe.demande_lien": ["Mot de passe oublié", "gris"],
  "mot_de_passe.lien_genere": ["Lien de réinitialisation", "or"],
  "mot_de_passe.reinitialise": ["Mot de passe changé", "bleu"],
  "mot_de_passe.reinitialisation_urgence": ["Réinitialisation d'urgence", "rouge"],
  "donnees.export_complet": ["Export des données", "or"],
};

const FILTRES = [["", "Toutes les actions"], ["connexion", "Connexions"], ["paiement", "Paiements"], ["inscription", "Réductions"],
  ["compte", "Comptes"], ["role", "Rôles et droits"], ["2fa", "Double authentification"], ["mot_de_passe", "Mots de passe"], ["donnees", "Exports"]];

/** Journal des actions sensibles, export complet des données et engagements de confidentialité (loi sénégalaise 2008-12, CDP). */
export function Securite() {
  const { peut } = useAuth();
  const [action, setAction] = useState("");
  const [q, setQ] = useState("");
  const [export_, setExport] = useState(false);
  const { data, isLoading } = useQuery({
    queryKey: ["journal", action, q],
    queryFn: () => api<Page<Entree>>(`/api/journal-actions?page_size=100&action=${action}&q=${encodeURIComponent(q)}`),
    enabled: peut("journal.voir"),
  });

  async function exporter() {
    setExport(true);
    try {
      await telecharger("/api/ecole/export", `export-ecole-${new Date().toISOString().slice(0, 10)}.zip`);
      toast.success("Export téléchargé");
    } catch (e) {
      toast.error(messageErreur(e));
    } finally {
      setExport(false);
    }
  }

  return (
    <div className="space-y-6">
      <EnTete titre="Sécurité et données" sousTitre="Qui a fait quoi, vos données à tout moment, et nos engagements de confidentialité." />

      <div className="grid gap-4 md:grid-cols-2">
        <Section titre="Vos données vous appartiennent">
          <div className="space-y-3 p-4 text-sm">
            <p>Téléchargez à tout moment l'intégralité des données de l'école (élèves, parents, inscriptions, échéances, paiements, notes, absences) en fichiers CSV lisibles dans Excel.</p>
            <Button onClick={exporter} disabled={export_ || !peut("donnees.exporter")}><Download /> {export_ ? "Préparation…" : "Exporter toutes les données (ZIP)"}</Button>
            {!peut("donnees.exporter") ? <p className="text-xs text-muted-foreground">Réservé aux rôles ayant le droit « Exporter les données ».</p> : null}
          </div>
        </Section>
        <Section titre="Confidentialité">
          <ul className="space-y-2 p-4 text-sm">
            <li className="flex gap-2"><FileLock2 className="mt-0.5 size-4 shrink-0 text-primary" /> Chaque école a sa base séparée : aucune autre école ne peut voir vos données.</li>
            <li className="flex gap-2"><ShieldCheck className="mt-0.5 size-4 shrink-0 text-primary" /> Mots de passe hachés, double authentification, connexions chiffrées (HTTPS).</li>
            <li className="flex gap-2"><History className="mt-0.5 size-4 shrink-0 text-primary" /> Les gestes sensibles (annulations, réductions, droits, exports) sont journalisés ci-dessous.</li>
            <li className="text-xs text-muted-foreground">Traitement conforme à la loi n° 2008-12 sur la protection des données personnelles (CDP, Sénégal). Pour toute demande d'accès, de rectification ou de suppression d'un élève ou d'un parent, adressez-vous à la direction.</li>
          </ul>
        </Section>
      </div>

      {peut("journal.voir") ? (
        <Section titre="Journal des actions sensibles">
          <div className="flex flex-wrap gap-2 border-b p-3">
            <Choix value={action} onChange={(e) => setAction(e.target.value)} className="h-9 w-56" aria-label="Type d'action">
              {FILTRES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </Choix>
            <Input placeholder="Rechercher un identifiant, un reçu…" value={q} onChange={(e) => setQ(e.target.value)} className="h-9 max-w-xs" />
          </div>
          {isLoading ? <Squelette /> : (
            <Liste className="rounded-none border-0 shadow-none">
              {data?.results.length ? data.results.map((j) => {
                const [libelle, ton] = LIBELLES[j.action] ?? [j.action, "gris" as const];
                const details = Object.entries(j.details || {}).filter(([, v]) => v !== "" && v !== null && v !== undefined);
                return (
                  <div key={j.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5 text-sm">
                    <span className="w-36 shrink-0 text-xs tabular-nums text-muted-foreground">{dateHeure(j.quand)}</span>
                    <Pastille ton={ton}>{libelle}</Pastille>
                    <span className="font-medium">{j.utilisateur_nom || j.identifiant || "—"}</span>
                    {j.objet ? <span className="text-muted-foreground">· {j.objet}</span> : null}
                    {details.length ? <span className="text-xs text-muted-foreground">({details.map(([k, v]) => `${k} : ${Array.isArray(v) ? v.join(", ") : String(v)}`).join(" · ")})</span> : null}
                    {j.ip ? <span className="ml-auto text-xs text-muted-foreground">{j.ip}</span> : null}
                  </div>
                );
              }) : <p className="p-6 text-center text-sm text-muted-foreground">Aucune action enregistrée.</p>}
            </Liste>
          )}
        </Section>
      ) : null}
    </div>
  );
}
