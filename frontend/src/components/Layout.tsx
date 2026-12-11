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
 * Mise en page commune (école et console), reprise d'AP2A Impact :
 * barre latérale sur ordinateur, barre du haut + barre du bas sur téléphone.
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

  const Logo = ({ petit }: { petit?: boolean }) =>
    marque.logo ? (
      <img src={marque.logo} alt="" className={cn("rounded-lg bg-white object-contain p-1", petit ? "h-8 w-8" : "h-10 w-10")} />
    ) : (
      <span className={cn("inline-flex items-center justify-center rounded-lg bg-marque font-heading font-bold text-sidebar",
        petit ? "size-8 text-sm" : "size-10 text-base")}>
        {initialesEcole(marque.nom)}
      </span>
    );

  return (
    <div className="min-h-dvh bg-background md:flex">
      {/* Ordinateur : barre latérale */}
      <aside className="sticky top-0 hidden h-dvh w-64 shrink-0 flex-col bg-sidebar text-sidebar-foreground md:flex">
        <div className="flex items-center gap-3 px-5 pb-6 pt-6">
          <Logo />
          <div className="min-w-0 leading-tight">
            <div className="truncate font-heading text-lg font-semibold">{marque.nom}</div>
            {marque.sousTitre ? <div className="truncate text-[11px] text-sidebar-muted">{marque.sousTitre}</div> : null}
          </div>
        </div>
        <button onClick={ouvrirRecherche} className="mx-3 mb-5 flex items-center gap-2.5 rounded-lg border border-sidebar-border bg-white/5 px-3 py-2 text-sm text-sidebar-muted hover:border-sidebar-muted hover:text-white">
          <Search className="size-4" /> <span className="flex-1 text-left">Rechercher</span>
          <kbd className="rounded border border-sidebar-border px-1.5 text-[11px]">Ctrl K</kbd>
        </button>
        <nav className="defilement-fin flex-1 space-y-1 overflow-y-auto px-3" aria-label="Menu principal">
          {visibles.map((g) => {
            const lien = (l: Lien, retrait: boolean) => (
              <NavLink key={l.vers} to={l.vers} end={l.vers === "/"}
                className={({ isActive }) => cn(
                  "group relative flex items-center gap-3 rounded-lg py-2 pr-3 text-sm font-medium transition-colors",
                  retrait ? "pl-10" : "pl-3",
                  isActive ? "bg-sidebar-active text-white" : "text-sidebar-foreground/75 hover:bg-white/5 hover:text-white",
                )}>
                {({ isActive }) => (
                  <>
                    {isActive ? <span className="absolute inset-y-2 left-0 w-[3px] rounded-r-full bg-marque" /> : null}
                    {retrait ? null : <l.icone className={cn("size-[18px]", isActive ? "text-marque" : "text-sidebar-muted group-hover:text-white")} />}
                    {l.libelle}
                  </>
                )}
              </NavLink>
            );
            if (!g.titre) return <div key="tete" className="space-y-0.5">{g.liens.map((l) => lien(l, false))}</div>;
            const ouvert = ouverte === g.titre;
            const Icone = g.icone ?? g.liens[0].icone;
            return (
              <div key={g.titre}>
                <button onClick={() => setOuverte(ouvert ? null : g.titre)} aria-expanded={ouvert}
                  className={cn("flex w-full items-center gap-3 rounded-lg px-3 py-2 text-sm font-semibold transition-colors hover:bg-white/5",
                    groupeActif === g.titre ? "text-white" : "text-sidebar-foreground/85")}>
                  <Icone className={cn("size-[18px]", groupeActif === g.titre ? "text-marque" : "text-sidebar-muted")} />
                  <span className="flex-1 text-left">{g.titre}</span>
                  {!ouvert && groupeActif === g.titre ? <span className="size-1.5 rounded-full bg-marque" /> : null}
                  <ChevronDown className={cn("size-4 text-sidebar-muted transition-transform", ouvert ? "rotate-180" : "")} />
                </button>
                <div className={cn("grid transition-[grid-template-rows] duration-200 motion-reduce:transition-none", ouvert ? "grid-rows-[1fr]" : "grid-rows-[0fr]")}>
                  <div className="overflow-hidden" inert={!ouvert}>
                    <div className="relative space-y-0.5 pb-1 pt-0.5 before:absolute before:inset-y-1 before:left-[1.3rem] before:w-px before:bg-sidebar-border">
                      {g.liens.map((l) => lien(l, true))}
                    </div>
                  </div>
                </div>
              </div>
            );
          })}
        </nav>
        <div className="m-3 flex items-center gap-1 rounded-xl bg-white/5 p-1.5">
          <div className="flex min-w-0 flex-1 items-center gap-3 p-1.5">
            <Avatar prenom={utilisateur.prenom} nom={utilisateur.nom} taille="sm" />
            <div className="min-w-0 flex-1 leading-tight">
              <div className="truncate text-sm font-medium">{utilisateur.prenom} {utilisateur.nom}</div>
              <div className="truncate text-[11px] text-sidebar-muted">{utilisateur.detail}</div>
            </div>
          </div>
          <button onClick={() => choisirMode(sombre ? "clair" : "sombre")} title={libelleMode} aria-label={libelleMode}
            className="rounded-lg p-2 text-sidebar-muted hover:bg-white/10 hover:text-white">
            {sombre ? <Sun className="size-4" /> : <Moon className="size-4" />}
          </button>
          <button onClick={() => setCompte(true)} title="Mon compte" aria-label="Mon compte"
            className="rounded-lg p-2 text-sidebar-muted hover:bg-white/10 hover:text-white">
            <UserCog className="size-4" />
          </button>
          <button onClick={deconnecter} title="Se déconnecter" aria-label="Se déconnecter"
            className="rounded-lg p-2 text-sidebar-muted hover:bg-white/10 hover:text-white">
            <LogOut className="size-4" />
          </button>
        </div>
      </aside>

      {/* Téléphone : barre du haut */}
      <header className="sticky top-0 z-30 flex items-center justify-between border-b border-border/60 bg-background/85 px-4 py-2.5 backdrop-blur-md md:hidden">
        <div className="flex min-w-0 items-center gap-2.5">
          <Logo petit />
          <span className="truncate font-heading text-lg font-semibold">{marque.nom}</span>
        </div>
        <button onClick={ouvrirRecherche} aria-label="Rechercher" className="-mr-2 rounded-lg p-2 text-muted-foreground hover:bg-muted">
          <Search className="size-5" />
        </button>
      </header>

      <div className="flex min-w-0 flex-1 flex-col">
        {bandeau}
        <main className="mx-auto w-full max-w-6xl flex-1 animate-apparition px-4 pb-28 pt-5 md:px-10 md:pb-12 md:pt-9" key={pathname}>
          <Outlet />
        </main>
      </div>

      {/* Téléphone : barre du bas */}
      {/* toujours présente : le bouton Menu donne accès à tous les écrans */}
      {(
        <nav className="fixed inset-x-0 bottom-0 z-30 border-t border-border/60 bg-card/95 pb-[env(safe-area-inset-bottom)] backdrop-blur-md md:hidden">
          <div className="grid" style={{ gridTemplateColumns: `repeat(${basLiens.length + 1}, minmax(0, 1fr))` }}>
            {basLiens.map(({ vers, libelle, court, icone: Icone }) => (
              <NavLink key={vers} to={vers} end={vers === "/"} className="flex flex-col items-center gap-1 py-2">
                {({ isActive }) => (
                  <>
                    <span className={cn("flex h-7 w-12 items-center justify-center rounded-full transition-colors", isActive ? "bg-primary-soft text-primary" : "text-muted-foreground")}>
                      <Icone className="size-5" />
                    </span>
                    <span className={cn("max-w-full truncate px-1 text-[11px]", isActive ? "font-semibold text-primary" : "text-muted-foreground")}>{court ?? libelle}</span>
                  </>
                )}
              </NavLink>
            ))}
            <button onClick={() => setMenu(true)} aria-expanded={menu} className="flex flex-col items-center gap-1 py-2">
              <span className={cn("flex h-7 w-12 items-center justify-center rounded-full", menu ? "bg-primary-soft text-primary" : "text-muted-foreground")}><LayoutGrid className="size-5" /></span>
              <span className="text-[11px] text-muted-foreground">Menu</span>
            </button>
          </div>
        </nav>
      )}
      {menu ? (
        <div className="fixed inset-0 z-40 md:hidden" role="dialog" aria-label="Menu">
          <div className="absolute inset-0 bg-voile" onClick={() => setMenu(false)} />
          <div className="absolute inset-x-0 bottom-0 max-h-[85dvh] animate-apparition overflow-y-auto rounded-t-3xl bg-card px-4 pb-[calc(1rem+env(safe-area-inset-bottom))] pt-3 shadow-haute">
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
            <button onClick={() => { setMenu(false); ouvrirRecherche(); }} className="mb-3 flex w-full items-center gap-2.5 rounded-xl border bg-muted/50 px-3 py-2.5 text-sm text-muted-foreground">
              <Search className="size-4" /> Élève, téléphone d'un parent, écran…
            </button>
            {visibles.map((g) => {
              const ls = g.liens.filter((l) => autres.includes(l));
              return ls.length ? (
                <div key={g.titre} className="mb-3">
                  <div className="px-1 pb-1.5 text-xs font-medium text-muted-foreground">{g.titre}</div>
                  <div className="grid grid-cols-3 gap-2">
                    {ls.map(({ vers, libelle, icone: Icone }) => (
                      <NavLink key={vers} to={vers} end={vers === "/"} className={({ isActive }) => cn("flex flex-col items-center gap-1.5 rounded-2xl p-2.5 text-center text-[11.5px] font-medium leading-tight",
                        isActive ? "bg-primary-soft text-accent-foreground" : "bg-muted/60 hover:bg-muted")}>
                        <Icone className="size-5 text-primary" /> {libelle}
                      </NavLink>
                    ))}
                  </div>
                </div>
              ) : null;
            })}
            <button onClick={deconnecter} className="mt-1 flex w-full items-center justify-center gap-2 rounded-xl border py-2.5 text-sm font-medium text-destructive">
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
