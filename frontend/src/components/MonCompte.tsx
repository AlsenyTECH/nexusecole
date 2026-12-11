import { useEffect, useState, type FormEvent } from "react";
import { KeyRound, ShieldCheck } from "lucide-react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { QR } from "@/components/QR";
import { toast } from "sonner";
import { Champ } from "@/components/design";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { api, messageErreur, post } from "@/lib/api";
import { useAuth } from "@/lib/auth";

/** Chacun modifie son identifiant de connexion, son nom, son téléphone et son mot de passe. */
export function MonCompte({ ouvert, fermer }: { ouvert: boolean; fermer: () => void }) {
  const { moi, recharger } = useAuth();
  const [f, setF] = useState({ email: "", prenom: "", nom: "", telephone: "", actuel: "", nouveau: "", confirmation: "" });
  const [envoi, setEnvoi] = useState(false);
  useEffect(() => {
    if (ouvert && moi) setF({ email: moi.email, prenom: moi.prenom, nom: moi.nom, telephone: moi.telephone, actuel: "", nouveau: "", confirmation: "" });
  }, [ouvert, moi]);
  const champ = (k: keyof typeof f) => ({ value: f[k], onChange: (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value }) });

  async function valider(e: FormEvent) {
    e.preventDefault();
    if (f.nouveau && f.nouveau !== f.confirmation) return toast.error("Les deux nouveaux mots de passe ne sont pas identiques.");
    setEnvoi(true);
    try {
      await api("/api/moi", { method: "PATCH", body: JSON.stringify({
        email: f.email.trim(), prenom: f.prenom.trim(), nom: f.nom.trim(), telephone: f.telephone.trim(),
        mot_de_passe_actuel: f.actuel, ...(f.nouveau ? { nouveau_mot_de_passe: f.nouveau } : {}) }) });
      toast.success(f.nouveau ? "Compte mis à jour : utilisez le nouveau mot de passe à la prochaine connexion." : "Compte mis à jour");
      await recharger();
      fermer();
    } catch (err) {
      toast.error(messageErreur(err));
    } finally {
      setEnvoi(false);
    }
  }

  return (
    <Dialog open={ouvert} onOpenChange={(o) => !o && fermer()}>
      <DialogContent className="max-h-[92dvh] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Mon compte</DialogTitle>
          <DialogDescription>Votre mot de passe actuel est demandé pour confirmer toute modification.</DialogDescription>
        </DialogHeader>
        <form onSubmit={valider} className="grid gap-4 sm:grid-cols-2">
          <Champ label="Identifiant de connexion (e-mail)" className="sm:col-span-2"><Input required autoComplete="username" {...champ("email")} /></Champ>
          <Champ label="Prénom"><Input {...champ("prenom")} /></Champ>
          <Champ label="Nom"><Input {...champ("nom")} /></Champ>
          <Champ label="Téléphone" className="sm:col-span-2"><Input type="tel" inputMode="tel" {...champ("telephone")} /></Champ>
          <Champ label="Nouveau mot de passe" aide="Laisser vide pour le garder. 10 caractères minimum, pas un mot de passe courant.">
            <Input type="password" autoComplete="new-password" minLength={10} {...champ("nouveau")} />
          </Champ>
          <Champ label="Confirmer le nouveau mot de passe"><Input type="password" autoComplete="new-password" {...champ("confirmation")} /></Champ>
          <Champ label="Mot de passe actuel" className="sm:col-span-2"><Input type="password" required autoComplete="current-password" {...champ("actuel")} /></Champ>
          <DialogFooter className="sm:col-span-2">
            <Button type="button" variant="secondary" onClick={fermer}>Annuler</Button>
            <Button type="submit" disabled={envoi}><KeyRound /> Enregistrer</Button>
          </DialogFooter>
        </form>
        <DeuxFacteurs />
      </DialogContent>
    </Dialog>
  );
}

/** Double authentification (application Google Authenticator, Microsoft Authenticator, Aegis…). */
function DeuxFacteurs() {
  const client = useQueryClient();
  const { data: etat } = useQuery({ queryKey: ["2fa"], queryFn: () => api<{ actif: boolean; codes_restants: number }>("/api/moi/deux-facteurs") });
  const [prep, setPrep] = useState<{ secret: string; uri: string } | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);
  const [code, setCode] = useState("");
  const [mdp, setMdp] = useState("");
  const [envoi, setEnvoi] = useState(false);

  async function action(nom: string, corps: Record<string, string> = {}) {
    setEnvoi(true);
    try {
      const r = await post<{ secret?: string; uri?: string; codes_secours?: string[]; actif?: boolean }>("/api/moi/deux-facteurs", { action: nom, ...corps });
      if (nom === "preparer") setPrep({ secret: r.secret!, uri: r.uri! });
      if (r.codes_secours) { setCodes(r.codes_secours); setPrep(null); }
      if (nom === "desactiver") toast.success("Double authentification désactivée");
      if (nom === "activer") toast.success("Double authentification activée");
      setCode(""); setMdp("");
      client.invalidateQueries({ queryKey: ["2fa"] });
    } catch (e) {
      toast.error(messageErreur(e));
    } finally {
      setEnvoi(false);
    }
  }

  if (!etat) return null;
  return (
    <div className="mt-2 rounded-xl border bg-muted/30 p-4">
      <div className="flex items-center gap-2 font-medium"><ShieldCheck className="size-4 text-primary" /> Double authentification
        <span className={"ml-auto rounded-full px-2 py-0.5 text-xs " + (etat.actif ? "bg-emerald-100 text-emerald-800" : "bg-muted text-muted-foreground")}>{etat.actif ? "active" : "inactive"}</span>
      </div>
      <p className="mt-1 text-xs text-muted-foreground">Recommandée pour la direction et la comptabilité : même avec votre mot de passe, personne ne peut entrer sans votre téléphone.</p>
      {codes ? (
        <div className="mt-3 space-y-2">
          <p className="text-sm font-medium">Codes de secours (chacun sert une seule fois) : notez-les et gardez-les en lieu sûr.</p>
          <div className="grid grid-cols-2 gap-1 rounded-lg bg-background p-3 font-mono text-sm">{codes.map((c) => <span key={c}>{c}</span>)}</div>
          <Button size="sm" variant="secondary" onClick={() => { navigator.clipboard?.writeText(codes.join("\n")); toast.success("Copiés"); }}>Copier</Button>
          <Button size="sm" variant="ghost" onClick={() => setCodes(null)}>J'ai noté mes codes</Button>
        </div>
      ) : etat.actif ? (
        <div className="mt-3 grid gap-2 sm:grid-cols-2">
          <p className="text-xs text-muted-foreground sm:col-span-2">Codes de secours restants : {etat.codes_restants}. Pour désactiver ou régénérer les codes : mot de passe + code.</p>
          <Input type="password" placeholder="Mot de passe" value={mdp} onChange={(e) => setMdp(e.target.value)} />
          <Input inputMode="numeric" placeholder="Code à 6 chiffres" value={code} onChange={(e) => setCode(e.target.value)} />
          <Button size="sm" variant="secondary" disabled={envoi} onClick={() => action("codes", { mot_de_passe: mdp, code })}>Nouveaux codes de secours</Button>
          <Button size="sm" variant="destructive" disabled={envoi} onClick={() => action("desactiver", { mot_de_passe: mdp, code })}>Désactiver</Button>
        </div>
      ) : prep ? (
        <div className="mt-3 flex flex-col items-center gap-3 text-center">
          <p className="text-sm">1. Scannez ce QR code avec votre application d'authentification.</p>
          <QR texte={prep.uri} taille={180} className="rounded-lg p-2" />
          <p className="break-all text-xs text-muted-foreground">ou saisissez la clé : <span className="font-mono">{prep.secret}</span></p>
          <p className="text-sm">2. Saisissez le code affiché :</p>
          <div className="flex gap-2">
            <Input inputMode="numeric" autoComplete="one-time-code" className="w-36 text-center font-mono tracking-widest" value={code} onChange={(e) => setCode(e.target.value)} />
            <Button disabled={envoi || code.length < 6} onClick={() => action("activer", { code })}>Activer</Button>
          </div>
        </div>
      ) : (
        <Button size="sm" className="mt-3" disabled={envoi} onClick={() => action("preparer")}>Activer la double authentification</Button>
      )}
    </div>
  );
}
