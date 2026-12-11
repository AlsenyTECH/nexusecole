import { useEffect, useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Save } from "lucide-react";
import { toast } from "sonner";
import { Champ, EnTete, Section, initialesEcole } from "@/components/design";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, messageErreur, patch } from "@/lib/api";
import { appliquerCouleurs } from "@/lib/couleurs";

type Identite = { nom: string; ville: string; telephone: string; email: string; logo_url: string; couleur_primaire: string; couleur_secondaire: string };

/** Identité de l'école : coordonnées (reçus, bulletins) et couleurs de l'application. */
export function Etablissement() {
  const client = useQueryClient();
  const { data } = useQuery({ queryKey: ["identite"], queryFn: () => api<Identite>("/api/ecole/identite") });
  const [f, setF] = useState<Identite | null>(null);
  useEffect(() => { if (data) setF(data); }, [data]);
  useEffect(() => { if (f) appliquerCouleurs(f.couleur_primaire, f.couleur_secondaire); }, [f?.couleur_primaire, f?.couleur_secondaire]); // eslint-disable-line react-hooks/exhaustive-deps

  async function enregistrer(e: FormEvent) {
    e.preventDefault();
    if (!f) return;
    try {
      const { nom: _nom, ...reste } = f;
      await patch("/api/ecole/identite", reste);
      toast.success("Établissement mis à jour");
      client.invalidateQueries({ queryKey: ["config"] });
      client.invalidateQueries({ queryKey: ["demarrage"] });
    } catch (err) {
      toast.error(messageErreur(err));
    }
  }

  if (!f) return null;
  const champ = (k: keyof Identite) => ({ value: f[k], onChange: (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value }) });
  return (
    <div className="space-y-6">
      <EnTete titre="Établissement" sousTitre="Ces informations apparaissent sur les reçus, les bulletins, les cartes et l'écran de connexion." />
      <form onSubmit={enregistrer} className="grid gap-6 lg:grid-cols-[1fr_320px]">
        <Section titre="Coordonnées et couleurs">
          <div className="grid gap-4 p-4 sm:grid-cols-2">
            <Champ label="Nom" aide="Fixé à la création ; contactez NexusEcole pour le modifier." className="sm:col-span-2"><Input value={f.nom} disabled /></Champ>
            <Champ label="Ville"><Input {...champ("ville")} /></Champ>
            <Champ label="Téléphone"><Input type="tel" {...champ("telephone")} /></Champ>
            <Champ label="E-mail" className="sm:col-span-2"><Input type="email" {...champ("email")} /></Champ>
            <Champ label="Adresse du logo (lien d'une image)" aide="PNG ou SVG carré, fond transparent de préférence." className="sm:col-span-2"><Input type="url" placeholder="https://…" {...champ("logo_url")} /></Champ>
            <Champ label="Couleur principale"><div className="flex gap-2"><input type="color" className="h-10 w-14 cursor-pointer rounded border" {...champ("couleur_primaire")} /><Input {...champ("couleur_primaire")} /></div></Champ>
            <Champ label="Couleur secondaire"><div className="flex gap-2"><input type="color" className="h-10 w-14 cursor-pointer rounded border" {...champ("couleur_secondaire")} /><Input {...champ("couleur_secondaire")} /></div></Champ>
          </div>
          <div className="flex justify-end border-t p-4"><Button type="submit"><Save /> Enregistrer</Button></div>
        </Section>
        <Section titre="Aperçu de l'en-tête">
          <div className="space-y-4 p-4">
            <div className="flex items-center gap-3 rounded-xl p-4 text-white" style={{ background: f.couleur_primaire }}>
              {f.logo_url ? <img src={f.logo_url} alt="" className="size-12 rounded-lg bg-white object-contain p-1" />
                : <span className="inline-flex size-12 items-center justify-center rounded-lg font-bold" style={{ background: f.couleur_secondaire, color: "#1d1d1d" }}>{initialesEcole(f.nom)}</span>}
              <div><div className="font-semibold">{f.nom}</div><div className="text-sm opacity-80">{[f.ville, f.telephone].filter(Boolean).join(" · ") || "Ville · téléphone"}</div></div>
            </div>
            <p className="text-xs text-muted-foreground">Les couleurs s'appliquent aussitôt à l'application pour tout le personnel et les familles.</p>
          </div>
        </Section>
      </form>
    </div>
  );
}
