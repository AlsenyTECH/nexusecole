import { useSearchParams } from "react-router-dom";
import { KeyRound, Presentation, ShieldCheck, UsersRound, type LucideIcon } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";
import { Comptes } from "@/pages/Comptes";
import { Enseignants } from "@/pages/Enseignants";
import { Personnel } from "@/pages/Personnel";
import { Roles } from "@/pages/Roles";

/** L'équipe de l'établissement en un seul endroit : enseignants, agents, comptes de connexion et droits. */
const ONGLETS: { id: string; libelle: string; icone: LucideIcon; droit: string; Page: () => React.ReactNode }[] = [
  { id: "enseignants", libelle: "Enseignants", icone: Presentation, droit: "utilisateurs.gerer", Page: Enseignants },
  { id: "personnel", libelle: "Personnel administratif", icone: UsersRound, droit: "utilisateurs.gerer", Page: Personnel },
  { id: "comptes", libelle: "Comptes et accès", icone: KeyRound, droit: "utilisateurs.gerer", Page: Comptes },
  { id: "roles", libelle: "Rôles et droits", icone: ShieldCheck, droit: "roles.gerer", Page: Roles },
];

export function Equipe() {
  const { peut } = useAuth();
  const [params, setParams] = useSearchParams();
  const onglets = ONGLETS.filter((o) => peut(o.droit));
  const actif = onglets.find((o) => o.id === params.get("onglet")) ?? onglets[0];
  if (!actif) return null;
  return (
    <div className="space-y-6">
      <nav className="-mx-4 flex gap-1 overflow-x-auto px-4 md:mx-0 md:px-0" aria-label="Équipe">
        {onglets.map((o) => (
          <button key={o.id} onClick={() => setParams({ onglet: o.id }, { replace: true })} aria-current={o.id === actif.id ? "page" : undefined}
            className={cn("inline-flex shrink-0 items-center gap-2 rounded-full border px-3.5 py-1.5 text-sm font-medium transition-colors",
              o.id === actif.id ? "border-primary bg-primary text-primary-foreground" : "border-border bg-card text-muted-foreground hover:text-foreground")}>
            <o.icone className="size-4" /> {o.libelle}
          </button>
        ))}
      </nav>
      <actif.Page />
    </div>
  );
}
