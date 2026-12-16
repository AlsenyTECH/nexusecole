import { useCallback, useEffect, useState, type ReactNode } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { ChevronDown, LayoutGrid, LogOut, Moon, Search, Sun, UserCog, type LucideIcon } from "lucide-react";
import { Recherche, useRaccourciRecherche } from "@/components/Recherche";
import { MonCompte } from "@/components/MonCompte";
import { Avatar, initialesEcole } from "@/components/design";
import { choisirMode, useSombre } from "@/lib/theme";
import { cn } from "@/lib/utils";

export type Lien = { vers: string; libelle: string; icone: LucideIcon; visible?: boolean; /** Libellé de la barre du bas (téléphone). */ court?: string };
/** Une section du menu (un service de l'établissement). Sans titre : liens affichés à plat, en tête. */
export type Groupe = { titre: string; icone?: LucideIcon; liens: Lien[] };

/**
 * Mise en page commune (école et console) :
 * barre latérale sur ordinateur, barre du haut + barre du bas sur téléphone.
 * Le menu ne montre que les rubriques ouvertes au rôle connecté.
 */
export function Layout({ groupes, bas, marque, utilisateur, deconnecter, bandeau }: {
  groupes: Groupe[];
  /** Chemins des écrans du quotidien (barre du bas sur téléphone). */
  bas: string[];
  marque: { nom: string; sousTitre?: string; logo?: string };
  utilisateur: { prenom: string; nom: string; detail: string };
  deconnecter: () => void;
  bandeau?: ReactNode;
}) {
  const sombre = useSombre();
  const libelleMode = sombre ? "Passer en mode clair" : "Passer en mode sombre";
  const [menu, setMenu] = useState(false);
  const [compte, setCompte] = useState(false);
  const [recherche, setRecherche] = useState(false);
  const ouvrirRecherche = useCallback(() => setRecherche(true), []);
  useRaccourciRecherche(ouvrirRecherche);
  const { pathname } = useLocation();
  useEffect(() => { setMenu(false); window.scrollTo(0, 0); }, [pathname]);

  const visibles = groupes
    .map((g) => ({ ...g, liens: g.liens.filter((l) => l.visible !== false) }))
    .filter((g) => g.liens.length);
  const tous = visibles.flatMap((g) => g.liens);
  // Les 4 premiers écrans visibles pour ce rôle (barre du bas sur téléphone)
  const basLiens = (bas.map((v) => tous.find((l) => l.vers === v)).filter(Boolean) as Lien[]).slice(0, 4);
  const autres = tous.filter((l) => !basLiens.includes(l));
  const correspond = (vers: string) => (vers === "/" ? pathname === "/" : pathname === vers || pathname.startsWith(`${vers}/`));
  const groupeActif = visibles.find((g) => g.titre && g.liens.some((l) => correspond(l.vers)))?.titre ?? null;
  // Une seule section ouverte à la fois : celle de l'écran affiché, ou celle qu'on vient de cliquer.
  const [ouverte, setOuverte] = useState<string | null>(groupeActif);
  useEffect(() => { if (groupeActif) setOuverte(groupeActif); }, [groupeActif]);

  // Peu de rubriques (enseignant, caissier, surveillant…) : liste à plat, sans sections à déplier.
  const aPlat = tous.length <= 9;
  const jour = new Date().toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" });

  const Logo = ({ petit }: { petit?: boolean }) =>
    marque.logo ? (
      <img src={marque.logo} alt="" className={cn("rounded-[11px] bg-white object-contain p-1", petit ? "size-9" : "size-10")} />
    ) : (
      <span className={cn("inline-flex shrink-0 items-center justify-center rounded-[11px] bg-marque font-bold text-marque-foreground",
        petit ? "size-9 text-sm" : "size-10")}>
        {initialesEcole(marque.nom)}
      </span>
    );

  const lien = (l: Lien, retrait: boolean) => (
    <NavLink key={l.vers} to={l.vers} end={l.vers === "/"}
      className={({ isActive }) => cn(
        "flex min-h-11 items-center gap-2.5 rounded-[10px] pr-3 text-[15px] font-medium transition-colors",
        retrait ? "min-h-10 pl-[42px] text-sm" : "pl-3",
        isActive ? "bg-primary text-primary-foreground" : "hover:bg-white/5 hover:text-white",
      )}>
      {retrait ? null : <l.icone className="size-5 shrink-0" strokeWidth={1.8} />}
      <span className="min-w-0 py-1.5 leading-snug">{l.libelle}</span>
    </NavLink>
  );

  return (
    <div className="min-h-dvh bg-background md:flex">
      {/* Ordinateur : barre latérale */}
      <aside className="sticky top-0 hidden h-dvh w-[272px] shrink-0 flex-col gap-[18px] bg-sidebar px-3.5 py-5 text-sidebar-foreground md:flex">
        <div className="flex items-center gap-3 px-1.5">
          <Logo />
          <div className="min-w-0 leading-tight">
            <div className="truncate font-bold text-white">{marque.nom}</div>
            {marque.sousTitre ? <div className="truncate text-[13px]">{marque.sousTitre}</div> : null}
          </div>
        </div>
        <nav className="defilement-fin -mx-1 flex-1 space-y-0.5 overflow-y-auto px-1" aria-label="Rubriques">
          {aPlat ? tous.map((l) => lien(l, false)) : visibles.map((g) => {
            if (!g.titre) return <div key="tete" className="space-y-0.5">{g.liens.map((l) => lien(l, false))}</div>;
            const ouvert = ouverte === g.titre;
            const Icone = g.icone ?? g.liens[0].icone;
            return (
              <div key={g.titre}>
                <button onClick={() => setOuverte(ouvert ? null : g.titre)} aria-expanded={ouvert}
                  className={cn("flex min-h-11 w-full items-center gap-2.5 rounded-[10px] px-3 text-[15px] font-medium transition-colors hover:bg-white/5 hover:text-white",
                    groupeActif === g.titre && "text-white")}>
                  <Icone className="size-5 shrink-0" strokeWidth={1.8} />
                  <span className="flex-1 text-left">{g.titre}</span>
                  {!ouvert && groupeActif === g.titre ? <span className="size-1.5 rounded-full bg-marque" /> : null}
                  <ChevronDown className={cn("size-4 opacity-70 transition-transform", ouvert ? "rotate-180" : "")} />
                </button>
                <div className={cn("grid transition-[grid-template-rows] duration-200 motion-reduce:transition-none", ouvert ? "grid-rows-[1fr]" : "grid-rows-[0fr]")}>
                  <div className="overflow-hidden" inert={!ouvert}>
                    <div className="space-y-0.5 pb-1.5 pt-0.5">{g.liens.map((l) => lien(l, true))}</div>
                  </div>
                </div>
              </div>
            );
          })}
        </nav>
        <div className="flex items-center gap-1 border-t border-white/[0.14] px-1.5 pt-3.5">
          <div className="min-w-0 flex-1 leading-snug">
            <div className="truncate font-bold text-white">{utilisateur.prenom} {utilisateur.nom}</div>
            <div className="truncate text-[13px]">{utilisateur.detail}</div>
          </div>
          <button onClick={() => choisirMode(sombre ? "clair" : "sombre")} title={libelleMode} aria-label={libelleMode}
            className="rounded-[10px] p-2 hover:bg-white/10 hover:text-white">
            {sombre ? <Sun className="size-[18px]" /> : <Moon className="size-[18px]" />}
          </button>
          <button onClick={() => setCompte(true)} title="Mon compte" aria-label="Mon compte"
            className="rounded-[10px] p-2 hover:bg-white/10 hover:text-white">
            <UserCog className="size-[18px]" />
          </button>
          <button onClick={deconnecter} title="Se déconnecter" aria-label="Se déconnecter"
            className="rounded-[10px] p-2 hover:bg-white/10 hover:text-white">
            <LogOut className="size-[18px]" />
          </button>
        </div>
      </aside>

      {/* Téléphone : barre du haut, à la couleur de la barre latérale */}
      <header className="sticky top-0 z-30 flex items-center justify-between gap-3 bg-sidebar px-4 py-2.5 text-sidebar-foreground md:hidden">
        <div className="flex min-w-0 items-center gap-2.5">
          <Logo petit />
          <div className="min-w-0 leading-tight">
            <div className="truncate font-bold text-white">{marque.nom}</div>
            <div className="truncate text-[13px] first-letter:uppercase">{jour}</div>
          </div>
        </div>
        <button onClick={ouvrirRecherche} aria-label="Rechercher" className="-mr-1.5 rounded-[10px] p-2.5 hover:bg-white/10 hover:text-white">
          <Search className="size-[22px]" strokeWidth={1.8} />
        </button>
      </header>

      <div className="flex min-w-0 flex-1 flex-col">
        {bandeau}
        {/* Ordinateur : recherche et date du jour, au-dessus de chaque écran */}
        <div className="no-print mx-auto hidden w-full max-w-[1240px] flex-wrap items-center gap-3 px-8 pt-6 md:flex">
          <button onClick={ouvrirRecherche}
            className="flex h-11 min-w-0 max-w-[520px] flex-1 basis-[280px] items-center gap-2.5 rounded-xl border border-border bg-card px-4 text-left text-muted-foreground hover:border-input">
            <Search className="size-[18px] shrink-0" strokeWidth={1.8} />
            <span className="min-w-0 flex-1 truncate">Chercher un élève, une classe, un écran</span>
            <kbd className="rounded-md border border-border px-1.5 text-[12px]">Ctrl K</kbd>
          </button>
          <span className="ml-auto text-muted-foreground first-letter:uppercase">{jour}</span>
        </div>
        <main className="mx-auto w-full max-w-[1240px] flex-1 animate-apparition px-4 pb-28 pt-4 md:px-8 md:pb-10 md:pt-6" key={pathname}>
          <Outlet />
        </main>
      </div>

      {/* Téléphone : barre du bas (les écrans du quotidien de ce rôle, puis le menu complet) */}
      <nav aria-label="Navigation" className="no-print fixed inset-x-0 bottom-0 z-30 border-t border-border bg-card px-1.5 pb-[calc(0.5rem+env(safe-area-inset-bottom))] pt-1 md:hidden">
        <div className="grid" style={{ gridTemplateColumns: `repeat(${basLiens.length + 1}, minmax(0, 1fr))` }}>
          {basLiens.map(({ vers, libelle, court, icone: Icone }) => (
            <NavLink key={vers} to={vers} end={vers === "/"}
              className={({ isActive }) => cn("flex min-h-14 flex-col items-center justify-center gap-[3px] text-xs",
                isActive ? "font-bold text-accent-foreground" : "font-medium text-muted-foreground")}>
              <Icone className="size-[22px]" strokeWidth={1.8} />
              <span className="max-w-full truncate px-1">{court ?? libelle}</span>
            </NavLink>
          ))}
          <button onClick={() => setMenu(true)} aria-expanded={menu}
            className={cn("flex min-h-14 flex-col items-center justify-center gap-[3px] text-xs", menu ? "font-bold text-accent-foreground" : "font-medium text-muted-foreground")}>
            <LayoutGrid className="size-[22px]" strokeWidth={1.8} />
            <span>Menu</span>
          </button>
        </div>
      </nav>
      {menu ? (
        <div className="fixed inset-0 z-40 md:hidden" role="dialog" aria-label="Menu">
          <div className="absolute inset-0 bg-voile" onClick={() => setMenu(false)} />
          <div className="absolute inset-x-0 bottom-0 max-h-[85dvh] animate-apparition overflow-y-auto rounded-t-[20px] bg-background px-4 pb-[calc(1rem+env(safe-area-inset-bottom))] pt-3 shadow-haute">
            <div className="mx-auto mb-3 h-1 w-10 rounded-full bg-border" />
            <div className="flex items-center gap-3 pb-3">
              <Avatar prenom={utilisateur.prenom} nom={utilisateur.nom} taille="sm" />
              <div className="min-w-0 flex-1 leading-tight">
                <div className="truncate text-sm font-semibold">{utilisateur.prenom} {utilisateur.nom}</div>
                <div className="truncate text-xs text-muted-foreground">{utilisateur.detail}</div>
              </div>
              <button onClick={() => choisirMode(sombre ? "clair" : "sombre")} aria-label={libelleMode} className="rounded-lg p-2 text-muted-foreground hover:bg-muted">
                {sombre ? <Sun className="size-5" /> : <Moon className="size-5" />}
              </button>
              <button onClick={() => { setMenu(false); setCompte(true); }} aria-label="Mon compte" className="rounded-lg p-2 text-muted-foreground hover:bg-muted"><UserCog className="size-5" /></button>
            </div>
            <button onClick={() => { setMenu(false); ouvrirRecherche(); }} className="mb-3 flex min-h-11 w-full items-center gap-2.5 rounded-xl border border-border bg-card px-3.5 text-muted-foreground">
              <Search className="size-4" /> Élève, téléphone d'un parent, écran…
            </button>
            {visibles.map((g) => {
              const ls = g.liens.filter((l) => autres.includes(l));
              return ls.length ? (
                <div key={g.titre} className="mb-3">
                  <div className="px-1 pb-1.5 text-[13px] font-bold text-muted-foreground">{g.titre}</div>
                  <div className="grid grid-cols-3 gap-2">
                    {ls.map(({ vers, libelle, icone: Icone }) => (
                      <NavLink key={vers} to={vers} end={vers === "/"} className={({ isActive }) => cn("flex min-h-[76px] flex-col items-center justify-center gap-1.5 rounded-xl border p-2 text-center text-xs font-medium leading-tight",
                        isActive ? "border-transparent bg-primary-soft font-bold text-accent-foreground" : "border-border bg-card hover:bg-muted")}>
                        <Icone className="size-[22px]" strokeWidth={1.8} /> {libelle}
                      </NavLink>
                    ))}
                  </div>
                </div>
              ) : null;
            })}
            <button onClick={deconnecter} className="mt-1 flex min-h-11 w-full items-center justify-center gap-2 rounded-xl border border-border bg-card font-medium text-destructive">
              <LogOut className="size-4" /> Se déconnecter
            </button>
          </div>
        </div>
      ) : null}
      <Recherche ouvert={recherche} fermer={() => setRecherche(false)} liens={tous} />
      <MonCompte ouvert={compte} fermer={() => setCompte(false)} />
    </div>
  );
}
