import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { CornerDownLeft, Layers, Search, UserRound, UsersRound, type LucideIcon } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";
import type { Lien } from "@/components/Layout";

type Resultats = {
  eleves: { id: number; nom: string; matricule: string; classe: string; actif: boolean }[];
  parents: { id: number; nom: string; telephone: string; enfants: { id: number; nom: string }[] }[];
  classes: { id: number; nom: string; niveau: string }[];
};
type Entree = { cle: string; groupe: string; icone: LucideIcon; titre: string; detail?: string; vers: string };

const sansAccents = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

/** Ouvre la recherche au clavier (Ctrl+K, ⌘K ou « / ») depuis n'importe quel écran. */
export function useRaccourciRecherche(ouvrir: () => void) {
  useEffect(() => {
    const f = (e: KeyboardEvent) => {
      const cible = e.target as HTMLElement;
      const saisie = cible.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(cible.tagName);
      if ((e.key.toLowerCase() === "k" && (e.ctrlKey || e.metaKey)) || (e.key === "/" && !saisie)) {
        e.preventDefault();
        ouvrir();
      }
    };
    window.addEventListener("keydown", f);
    return () => window.removeEventListener("keydown", f);
  }, [ouvrir]);
}

export function Recherche({ ouvert, fermer, liens }: { ouvert: boolean; fermer: () => void; liens: Lien[] }) {
  const { peut } = useAuth();
  const naviguer = useNavigate();
  const [q, setQ] = useState("");
  const [differe, setDiffere] = useState("");
  const [actif, setActif] = useState(0);
  const liste = useRef<HTMLDivElement>(null);
  useEffect(() => { const t = setTimeout(() => setDiffere(q.trim()), 180); return () => clearTimeout(t); }, [q]);
  useEffect(() => { if (!ouvert) { setQ(""); setDiffere(""); } }, [ouvert]);

  const { data, isFetching } = useQuery({
    queryKey: ["recherche", differe], enabled: ouvert && differe.length >= 2 && peut("eleves.voir"),
    queryFn: () => api<Resultats>(`/api/recherche?q=${encodeURIComponent(differe)}`), staleTime: 15_000,
  });

  const entrees = useMemo<Entree[]>(() => {
    const n = sansAccents(q.trim());
    const pages = liens.filter((l) => !n || sansAccents(l.libelle).includes(n)).slice(0, n ? 5 : 8)
      .map((l) => ({ cle: `p${l.vers}`, groupe: "Aller à", icone: l.icone, titre: l.libelle, vers: l.vers }));
    if (!n || differe.length < 2 || !data) return pages;
    return [
      ...data.eleves.map((e) => ({ cle: `e${e.id}`, groupe: "Élèves", icone: UserRound, titre: e.nom,
        detail: [e.classe || "sans classe", e.matricule, e.actif ? "" : "parti"].filter(Boolean).join(", "), vers: `/eleves/${e.id}` })),
      ...data.parents.flatMap((p) => p.enfants.slice(0, 1).map((enf) => ({ cle: `r${p.id}`, groupe: "Parents", icone: UsersRound, titre: p.nom,
        detail: `${p.telephone}, parent de ${p.enfants.map((x) => x.nom).join(", ")}`, vers: `/eleves/${enf.id}` }))),
      ...data.classes.map((c) => ({ cle: `c${c.id}`, groupe: "Classes", icone: Layers, titre: c.nom, detail: c.niveau || undefined, vers: `/eleves?classe=${c.id}` })),
      ...pages,
    ];
  }, [q, differe, data, liens]);
  useEffect(() => setActif(0), [entrees.length, differe]);
  useEffect(() => { liste.current?.querySelector(`[data-index="${actif}"]`)?.scrollIntoView({ block: "nearest" }); }, [actif]);

  function aller(e?: Entree) {
    if (!e) return;
    fermer();
    naviguer(e.vers);
  }
  function clavier(ev: React.KeyboardEvent) {
    if (ev.key === "ArrowDown") { ev.preventDefault(); setActif((a) => Math.min(entrees.length - 1, a + 1)); }
    if (ev.key === "ArrowUp") { ev.preventDefault(); setActif((a) => Math.max(0, a - 1)); }
    if (ev.key === "Enter") { ev.preventDefault(); aller(entrees[actif]); }
  }

  let groupe = "";
  const rendu: ReactNode[] = [];
  entrees.forEach((e, i) => {
    if (e.groupe !== groupe) {
      groupe = e.groupe;
      rendu.push(<div key={`g${groupe}`} className="px-3 pb-1 pt-3 text-xs font-medium text-muted-foreground">{groupe}</div>);
    }
    rendu.push(
      <button key={e.cle} data-index={i} onClick={() => aller(e)} onMouseMove={() => setActif(i)} role="option" aria-selected={i === actif}
        className={cn("flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left", i === actif ? "bg-primary-soft" : "")}>
        <span className={cn("inline-flex size-8 shrink-0 items-center justify-center rounded-lg", i === actif ? "bg-primary text-primary-foreground" : "bg-muted text-muted-foreground")}>
          <e.icone className="size-4" />
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-medium">{e.titre}</span>
          {e.detail ? <span className="block truncate text-xs text-muted-foreground">{e.detail}</span> : null}
        </span>
        {i === actif ? <CornerDownLeft className="hidden size-4 text-muted-foreground sm:block" /> : null}
      </button>,
    );
  });

  const vide = differe.length >= 2 && !isFetching && data && !entrees.length;
  return (
    <DialogPrimitive.Root open={ouvert} onOpenChange={(o) => !o && fermer()}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-voile backdrop-blur-[2px]" />
        <DialogPrimitive.Content onKeyDown={clavier} aria-describedby={undefined}
          className="fixed inset-0 z-50 flex flex-col bg-card animate-apparition sm:inset-x-auto sm:left-1/2 sm:top-[12vh] sm:h-auto sm:max-h-[70vh] sm:w-[36rem] sm:-translate-x-1/2 sm:rounded-2xl sm:border sm:shadow-haute">
          <DialogPrimitive.Title className="sr-only">Rechercher</DialogPrimitive.Title>
          <div className="flex items-center gap-3 border-b px-4 pt-[env(safe-area-inset-top)]">
            <Search className={cn("size-5 shrink-0", isFetching ? "animate-pulse text-primary" : "text-muted-foreground")} />
            <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} role="combobox" aria-expanded aria-controls="resultats-recherche"
              placeholder={peut("eleves.voir") ? "Élève, matricule, téléphone d'un parent, classe ou écran" : "Aller à un écran"}
              className="h-14 min-w-0 flex-1 bg-transparent text-base outline-none placeholder:text-muted-foreground" />
            <DialogPrimitive.Close className="rounded-lg px-2 py-1 text-sm text-muted-foreground hover:bg-muted">
              <span className="sm:hidden">Fermer</span><kbd className="hidden rounded border px-1.5 text-xs sm:inline">Échap</kbd>
            </DialogPrimitive.Close>
          </div>
          <div ref={liste} id="resultats-recherche" role="listbox" className="flex-1 overflow-y-auto p-2">
            {rendu}
            {vide ? <p className="px-3 py-8 text-center text-sm text-muted-foreground">Aucun résultat pour « {differe} ». Essayez le matricule ou le téléphone d'un parent.</p> : null}
          </div>
          <div className="hidden items-center gap-4 border-t px-4 py-2 text-xs text-muted-foreground sm:flex">
            <span><kbd className="rounded border px-1">↑</kbd> <kbd className="rounded border px-1">↓</kbd> choisir</span>
            <span><kbd className="rounded border px-1">Entrée</kbd> ouvrir</span>
            <span className="ml-auto"><kbd className="rounded border px-1">Ctrl</kbd> + <kbd className="rounded border px-1">K</kbd> depuis n'importe où</span>
          </div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
