import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, ChevronRight, Circle, Rocket, X } from "lucide-react";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

type Etape = { code: string; titre: string; texte: string; fait: boolean; lien: string };
const CLE = "nexus.demarrage.masque";

/** « Votre école en N étapes » : affiché à la direction tant que la mise en route n'est pas terminée. */
export function Demarrage() {
  const [masque, setMasque] = useState(() => { try { return localStorage.getItem(CLE) === "1"; } catch { return false; } });
  const { data } = useQuery({ queryKey: ["demarrage"], queryFn: () => api<{ etapes: Etape[]; faites: number; total: number }>("/api/ecole/demarrage"), enabled: !masque });
  if (masque || !data || data.faites === data.total) return null;
  const suivante = data.etapes.find((e) => !e.fait);
  return (
    <section className="overflow-hidden rounded-2xl border bg-card shadow-carte">
      <div className="flex items-center gap-3 border-b bg-gradient-to-r from-primary-soft to-transparent px-4 py-3">
        <span className="inline-flex size-9 items-center justify-center rounded-xl bg-primary text-primary-foreground"><Rocket className="size-4" /></span>
        <div className="flex-1">
          <div className="font-semibold">Votre école en {data.total} étapes</div>
          <div className="text-xs text-muted-foreground">{data.faites} sur {data.total} faites — comptez une heure pour tout mettre en place.</div>
        </div>
        <div className="hidden h-2 w-32 overflow-hidden rounded-full bg-muted sm:block"><div className="h-full rounded-full bg-primary transition-all" style={{ width: `${(100 * data.faites) / data.total}%` }} /></div>
        <button aria-label="Masquer" className="rounded p-1 text-muted-foreground hover:bg-muted" onClick={() => { try { localStorage.setItem(CLE, "1"); } catch { /* */ } setMasque(true); }}><X className="size-4" /></button>
      </div>
      <ol className="divide-y">
        {data.etapes.map((e, i) => (
          <li key={e.code}>
            <Link to={e.lien} className={cn("flex items-center gap-3 px-4 py-3 transition-colors hover:bg-muted/50", e === suivante && "bg-or-soft/40")}>
              {e.fait ? <CheckCircle2 className="size-5 shrink-0 text-emerald-600" /> : <Circle className="size-5 shrink-0 text-muted-foreground/50" />}
              <div className="min-w-0 flex-1">
                <div className={cn("font-medium", e.fait && "text-muted-foreground line-through decoration-1")}>{i + 1}. {e.titre}</div>
                <div className="truncate text-xs text-muted-foreground">{e.texte}</div>
              </div>
              {e === suivante ? <span className="hidden rounded-full bg-primary px-2.5 py-0.5 text-xs font-medium text-primary-foreground sm:inline">À faire maintenant</span> : null}
              <ChevronRight className="size-4 text-muted-foreground" />
            </Link>
          </li>
        ))}
      </ol>
    </section>
  );
}
