import { useEffect, useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, Save, Smartphone } from "lucide-react";
import { toast } from "sonner";
import { Champ, EnTete, Pastille, Section, initialesEcole } from "@/components/design";
import { Switch } from "@/components/ui/switch";
import { ReglagesIA } from "@/components/ia";
import { useAuth } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, messageErreur, patch } from "@/lib/api";
import { appliquerCouleurs, themeDe, THEMES } from "@/lib/couleurs";
import { cn } from "@/lib/utils";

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
  const theme = themeDe(f.couleur_primaire, f.couleur_secondaire);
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
            <fieldset className="space-y-2 sm:col-span-2">
              <legend className="text-[13px] font-medium">Thème de l'application</legend>
              <div className="grid grid-cols-2 gap-2.5 lg:grid-cols-4">
                {THEMES.map((t) => {
                  const choisi = theme?.code === t.code;
                  return (
                    <button key={t.code} type="button" aria-pressed={choisi}
                      onClick={() => setF({ ...f, couleur_primaire: t.primaire, couleur_secondaire: t.secondaire })}
                      className={cn("overflow-hidden rounded-xl border text-left", choisi ? "border-primary ring-2 ring-primary/25" : "border-border hover:border-input")}>
                      {/* Aperçu : la barre latérale, la couleur de marque et l'accent du thème */}
                      <span aria-hidden className="flex h-14" style={{ background: t.palette.fond }}>
                        <span className="w-1/3" style={{ background: t.palette.barre }} />
                        <span className="flex flex-1 items-center gap-1.5 px-2.5">
                          <span className="h-5 flex-1 rounded-md" style={{ background: t.palette.marque }} />
                          <span className="size-5 rounded-md" style={{ background: t.palette.accent }} />
                        </span>
                      </span>
                      <span className="flex min-h-11 items-center justify-between gap-2 border-t border-border bg-card px-3 font-medium">
                        {t.nom} {choisi ? <Check className="size-4 text-primary" /> : null}
                      </span>
                    </button>
                  );
                })}
              </div>
              <p className="text-xs text-muted-foreground">
                {theme ? `Thème ${theme.nom}. Chacun choisit ensuite le mode clair ou sombre (« Nuit ») sur son appareil.`
                  : "Couleurs sur mesure : toute la palette est calculée à partir des deux couleurs ci-dessous."}
              </p>
            </fieldset>
            <Champ label="Couleur principale" aide="Pour une école qui tient à ses propres couleurs."><div className="flex gap-2"><input type="color" aria-label="Choisir la couleur principale" className="h-11 w-14 cursor-pointer rounded-lg border border-input" {...champ("couleur_primaire")} /><Input {...champ("couleur_primaire")} /></div></Champ>
            <Champ label="Couleur secondaire"><div className="flex gap-2"><input type="color" aria-label="Choisir la couleur secondaire" className="h-11 w-14 cursor-pointer rounded-lg border border-input" {...champ("couleur_secondaire")} /><Input {...champ("couleur_secondaire")} /></div></Champ>
          </div>
          <div className="flex justify-end border-t p-4"><Button type="submit"><Save /> Enregistrer</Button></div>
        </Section>
        <Section titre="Aperçu de l'en-tête">
          <div className="space-y-4 p-4">
            <div className="flex items-center gap-3 rounded-xl bg-sidebar p-4 text-sidebar-foreground">
              {f.logo_url ? <img src={f.logo_url} alt="" className="size-12 rounded-[11px] bg-white object-contain p-1" />
                : <span className="inline-flex size-12 items-center justify-center rounded-[11px] bg-marque font-bold text-marque-foreground">{initialesEcole(f.nom)}</span>}
              <div><div className="font-bold text-white">{f.nom}</div><div className="text-sm">{[f.ville, f.telephone].filter(Boolean).join(", ") || "Ville, téléphone"}</div></div>
            </div>
            <p className="text-xs text-muted-foreground">Les couleurs s'appliquent aussitôt à l'application pour tout le personnel et les familles.</p>
          </div>
        </Section>
      </form>
      <PaiementMobile />
      <ReglagesIA />
    </div>
  );
}

type EtatPaiement = { wave: { actif: boolean; cle_saisie: boolean; secret_saisi: boolean }; simulation: boolean; webhook_wave: string };

/** Compte Wave Business de l'école : les parents paient en ligne, l'argent arrive directement sur ce compte. */
function PaiementMobile() {
  const { peut } = useAuth();
  const client = useQueryClient();
  const { data } = useQuery({ queryKey: ["paiement-mobile"], queryFn: () => api<EtatPaiement>("/api/paiements-mobiles/reglages"),
    enabled: peut("frais.parametrer") });
  const [cle, setCle] = useState("");
  const [secret, setSecret] = useState("");
  if (!data) return null;

  async function enregistrer(d: Record<string, unknown>) {
    try {
      client.setQueryData(["paiement-mobile"], await patch<EtatPaiement>("/api/paiements-mobiles/reglages", d));
      setCle("");
      setSecret("");
      toast.success("Paiement mobile mis à jour");
    } catch (err) {
      toast.error(messageErreur(err));
    }
  }

  return (
    <Section titre="Paiement en ligne (Wave)" action={data.wave.actif ? <Pastille ton="vert">Actif</Pastille>
      : data.simulation ? <Pastille ton="or">Démonstration</Pastille> : <Pastille ton="gris">Inactif</Pastille>}>
      <div className="grid gap-4 p-4 lg:grid-cols-2">
        <div className="space-y-3 text-sm">
          <p className="flex items-start gap-2"><Smartphone className="mt-0.5 size-4 shrink-0 text-primary" />
            Les parents règlent les échéances depuis leur téléphone ; le reçu est émis et envoyé automatiquement à la confirmation de Wave.</p>
          <ol className="list-decimal space-y-1 pl-5 text-muted-foreground">
            <li>Dans votre espace Wave Business : Développeurs → créez une clé d'API « Checkout ».</li>
            <li>Ajoutez un webhook vers l'adresse ci-dessous et copiez son secret.</li>
            <li>Collez la clé et le secret ici, puis activez.</li>
          </ol>
          <div className="flex items-center gap-2 rounded-lg bg-muted px-3 py-2 font-mono text-xs">
            <span className="min-w-0 flex-1 truncate">{data.webhook_wave}</span>
            <button type="button" aria-label="Copier l'adresse" onClick={() => { navigator.clipboard?.writeText(data.webhook_wave); toast.success("Adresse copiée"); }}>
              <Copy className="size-4" />
            </button>
          </div>
          <p className="text-xs text-muted-foreground">Orange Money et Free Money : importez le relevé dans Finances → Rapprochement, les paiements sont reconnus automatiquement.</p>
        </div>
        <div className="space-y-3">
          <Champ label="Clé d'API Wave" aide={data.wave.cle_saisie ? "Enregistrée (chiffrée). Saisissez-en une nouvelle pour la remplacer." : undefined}>
            <Input type="password" autoComplete="off" value={cle} onChange={(e) => setCle(e.target.value)} placeholder={data.wave.cle_saisie ? "••••••••" : "wave_sn_prod_…"} />
          </Champ>
          <Champ label="Secret du webhook" aide={data.wave.secret_saisi ? "Enregistré (chiffré)." : undefined}>
            <Input type="password" autoComplete="off" value={secret} onChange={(e) => setSecret(e.target.value)} placeholder={data.wave.secret_saisi ? "••••••••" : "wave_sn_WHS_…"} />
          </Champ>
          <div className="flex items-center justify-between gap-3">
            <label className="flex items-center gap-2 text-sm">
              <Switch checked={data.wave.actif} disabled={!(data.wave.cle_saisie && data.wave.secret_saisi)}
                onCheckedChange={(v) => enregistrer({ wave_actif: v })} /> Paiement Wave activé
            </label>
            <Button type="button" disabled={!cle && !secret}
              onClick={() => enregistrer({ ...(cle && { wave_cle_api: cle }), ...(secret && { wave_secret_webhook: secret }) })}>
              <Save /> Enregistrer les clés
            </Button>
          </div>
        </div>
      </div>
    </Section>
  );
}
