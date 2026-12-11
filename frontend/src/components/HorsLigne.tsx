import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { CloudOff, RefreshCw, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/lib/auth";
import { retirer, synchroniser, useFileAttente } from "@/lib/horsLigne";

/** Bandeau : réseau coupé, saisies en attente d'envoi, renvoi automatique au retour de la connexion. */
export function HorsLigne() {
  const { moi } = useAuth();
  const client = useQueryClient();
  const file = useFileAttente(moi?.id);
  const [enLigne, setEnLigne] = useState(typeof navigator === "undefined" ? true : navigator.onLine);
  const [envoi, setEnvoi] = useState(false);

  async function envoyer() {
    if (!moi) return;
    setEnvoi(true);
    const n = await synchroniser(moi.id);
    setEnvoi(false);
    if (n) {
      toast.success(`${n} saisie(s) faite(s) hors ligne envoyée(s)`);
      client.invalidateQueries();
    }
  }

  useEffect(() => {
    const allume = () => { setEnLigne(true); envoyer(); };
    const eteint = () => setEnLigne(false);
    window.addEventListener("online", allume);
    window.addEventListener("offline", eteint);
    if (navigator.onLine) envoyer();
    return () => { window.removeEventListener("online", allume); window.removeEventListener("offline", eteint); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [moi?.id]);

  if (enLigne && !file.length) return null;
  const refusees = file.filter((x) => x.erreur);
  return (
    <div className={`rounded-xl border p-3 text-sm ${enLigne ? "border-or/40 bg-or-soft" : "border-[#14201c]/15 bg-[#14201c] text-white"}`} role="status">
      <div className="flex flex-wrap items-center gap-2">
        <CloudOff className="size-4 shrink-0" />
        <span className="flex-1 font-medium">
          {enLigne ? "Connexion rétablie" : "Hors ligne : les dernières données consultées restent affichées."}
          {file.length ? ` ${file.length - refusees.length} saisie(s) en attente d'envoi.` : ""}
        </span>
        {enLigne && file.length > refusees.length ? (
          <Button size="sm" onClick={envoyer} disabled={envoi}><RefreshCw className={envoi ? "animate-spin" : ""} /> Envoyer maintenant</Button>
        ) : null}
      </div>
      {file.length ? (
        <ul className="mt-2 space-y-1 text-xs">
          {file.map((x) => (
            <li key={x.id} className="flex items-center gap-2">
              <span className="flex-1">{x.libelle}{x.erreur ? <span className="text-rose-600"> — refusé : {x.erreur}</span> : null}</span>
              {x.erreur ? <button onClick={() => retirer(x.id)} className="inline-flex items-center gap-1 underline"><Trash2 className="size-3" /> Abandonner</button> : null}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
