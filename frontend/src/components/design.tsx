import { Children, type ReactNode, type SelectHTMLAttributes } from "react";
import { Link } from "react-router-dom";
import { pays } from "@/lib/format";
import type { LucideIcon } from "lucide-react";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";

// Composants de mise en page communs à tous les écrans (maquettes NexusEcole : cartes à plat,
// filets fins, titres en Bricolage Grotesque, cibles de 44 px).

const TEINTES = [
  "bg-primary-soft text-accent-foreground", "bg-[#e6eefb] text-[#1f4e99]", "bg-[#fdf3d8] text-[#7a5600]",
  "bg-[#fbe8ef] text-[#9b2c55]", "bg-[#ece8fb] text-[#4f3aa3]",
];
const teinte = (t: string) => TEINTES[[...t].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7) % TEINTES.length];
const TAILLES = { sm: "size-8 text-xs", md: "size-10 text-sm", lg: "size-16 text-xl" };

/** Initiales sur une pastille de couleur stable (déduite du nom). */
export function Avatar({ prenom = "", nom = "", taille = "md", className }: {
  prenom?: string; nom?: string; taille?: keyof typeof TAILLES; className?: string;
}) {
  const initiales = `${prenom.trim()[0] ?? ""}${nom.trim()[0] ?? ""}`.toUpperCase() || "?";
  return (
    <span aria-hidden className={cn("inline-flex shrink-0 items-center justify-center rounded-full font-heading font-semibold",
      teinte(`${prenom}${nom}`), TAILLES[taille], className)}>
      {initiales}
    </span>
  );
}

/** Indicateur chiffré : icône teintée, valeur, libellé. */
export function Indicateur({ icone: Icone, valeur, libelle, detail, ton = "vert" }: {
  icone: LucideIcon; valeur: ReactNode; libelle: string; detail?: ReactNode; ton?: "vert" | "or" | "bleu" | "rose";
}) {
  const tons = {
    vert: "bg-primary-soft text-accent-foreground", or: "bg-alerte-soft text-alerte",
    bleu: "bg-[#e6eefb] text-[#1f4e99]", rose: "bg-[#fbe8ef] text-[#9b2c55]",
  };
  return (
    <div className="flex h-full flex-col gap-3 rounded-xl border border-border bg-card p-4">
      <span className={cn("inline-flex size-9 items-center justify-center rounded-lg [&_svg]:size-[18px]", tons[ton])}><Icone /></span>
      <div>
        <div className="font-heading text-[22px] font-bold leading-tight sm:text-[26px]">{valeur ?? "…"}</div>
        <div className="text-[13px] text-muted-foreground">{libelle}</div>
        {detail ? <div className="mt-1 text-xs text-muted-foreground">{detail}</div> : null}
      </div>
    </div>
  );
}

/** En-tête de page : titre, sous-titre et actions à droite. */
export function EnTete({ titre, sousTitre, actions }: { titre: string; sousTitre?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-[26px] font-bold leading-[1.15] md:text-[32px]">{titre}</h1>
        {sousTitre ? <p className="mt-1.5 max-w-[62ch] text-muted-foreground">{sousTitre}</p> : null}
      </div>
      {actions ? <div className="flex flex-wrap gap-2">{actions}</div> : null}
    </div>
  );
}

/** Bandeau d'accueil : bloc plein à la couleur de la barre latérale, titre en blanc. */
export function Bandeau({ surtitre, titre, texte, children }: { surtitre?: string; titre: string; texte?: string; children?: ReactNode }) {
  return (
    <div className="rounded-2xl bg-sidebar p-5 text-sidebar-foreground md:p-7">
      {surtitre ? <p className="text-[13px] first-letter:uppercase">{surtitre}</p> : null}
      <h1 className="mt-1 text-[26px] font-bold leading-[1.15] text-white md:text-[32px]">{titre}</h1>
      {texte ? <p className="mt-1.5 max-w-[62ch] md:text-base">{texte}</p> : null}
      {children ? <div className="mt-5 flex flex-wrap gap-2">{children}</div> : null}
    </div>
  );
}

/** Titre de section, avec un lien ou un bouton à droite. */
export function Section({ titre, action, children, className }: { titre: string; action?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cn("space-y-3", className)}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
        <h2 className="text-[17px] font-bold md:text-lg">{titre}</h2>
        {action}
      </div>
      {children}
    </section>
  );
}

/** Liste encadrée : lignes séparées, coins arrondis. */
export function Liste({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn("divide-y divide-border overflow-hidden rounded-xl border border-border bg-card", className)}>{children}</div>;
}

/** Squelette de chargement. */
export function Squelette({ lignes = 5 }: { lignes?: number }) {
  return (
    <Liste>
      {Array.from({ length: lignes }).map((_, i) => (
        <div key={i} className="flex items-center gap-3 px-4 py-3.5">
          <span className="size-10 animate-pulse rounded-full bg-muted" />
          <span className="flex-1 space-y-2">
            <span className="block h-3.5 w-2/5 animate-pulse rounded bg-muted" />
            <span className="block h-3 w-3/5 animate-pulse rounded bg-muted/70" />
          </span>
        </div>
      ))}
    </Liste>
  );
}

/** Champ de formulaire : libellé, contrôle, aide. */
export function Champ({ label, aide, children, className }: { label: string; aide?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <div className={cn("space-y-1.5", className)}>
      <Label className="text-[13px] font-medium">{label}</Label>
      {children}
      {aide ? <p className="text-xs text-muted-foreground">{aide}</p> : null}
    </div>
  );
}

const COULEURS_PASTILLE = {
  vert: "bg-ok-soft text-ok",
  or: "bg-alerte-soft text-alerte",
  rouge: "bg-danger-soft text-danger",
  bleu: "bg-primary-soft text-accent-foreground",
  gris: "bg-muted text-muted-foreground",
};

/** Pastille de statut avec point de couleur. */
export function Pastille({ ton, children, className }: { ton: keyof typeof COULEURS_PASTILLE; children: ReactNode; className?: string }) {
  return (
    <span className={cn("inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-[3px] text-[13px] font-bold", COULEURS_PASTILLE[ton], className)}>
      <span className="size-1.5 rounded-full bg-current" />
      {children}
    </span>
  );
}

/** Sélecteur natif stylé comme les champs (léger et efficace sur téléphone). */
export function Choix({ className, ...props }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      className={cn("flex h-11 w-full rounded-lg border border-input bg-card px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/50", className)}
      {...props}
    />
  );
}

/** Carte de contenu : surface blanche, filet, coins de 16 px, titre facultatif. */
export function Carte({ titre, note, action, children, className }: {
  titre?: string; note?: ReactNode; action?: ReactNode; children: ReactNode; className?: string;
}) {
  return (
    <section className={cn("flex min-w-0 flex-col gap-3 rounded-xl border border-border bg-card p-4 md:p-[22px]", className)}>
      {titre ? (
        <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1">
          <div className="min-w-0">
            <h2 className="text-lg font-bold md:text-xl">{titre}</h2>
            {note ? <p className="mt-0.5 text-sm text-muted-foreground">{note}</p> : null}
          </div>
          {action}
        </div>
      ) : null}
      {children}
    </section>
  );
}

/** Étiquette de service ou de catégorie, à la teinte du thème. */
export function Etiquette({ children, className }: { children: ReactNode; className?: string }) {
  return <span className={cn("inline-flex w-fit rounded-full bg-primary-soft px-2.5 py-[3px] text-[13px] font-bold text-accent-foreground", className)}>{children}</span>;
}

/** Pièce du parapheur : un document à signer, reconnaissable à son coin coupé. */
export function Piece({ service, titre, detail, children }: { service: string; titre: string; detail?: ReactNode; children?: ReactNode }) {
  return (
    <article className="flex min-w-0 flex-col gap-2.5 rounded-[4px_16px_16px_16px] border border-border bg-card p-4 md:p-5">
      <Etiquette>{service}</Etiquette>
      <h2 className="text-[19px] font-bold leading-tight md:text-xl">{titre}</h2>
      {detail ? <p className="flex-1 text-sm text-muted-foreground md:text-[15px]">{detail}</p> : <span className="flex-1" />}
      {children ? <div className="flex flex-wrap items-center gap-2">{children}</div> : null}
    </article>
  );
}

const COLONNES = ["", "lg:grid-cols-1", "lg:grid-cols-2", "lg:grid-cols-3", "lg:grid-cols-4"];

/** Bande de chiffres : une seule carte, les valeurs séparées par un filet (2 colonnes sur téléphone). */
export function Chiffres({ children, className }: { children: ReactNode; className?: string }) {
  const n = Math.min(4, Children.toArray(children).length);
  return (
    // Le filet entre les cases est le fond de la grille, vu à travers un écart d'un pixel.
    <section className={cn("grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-border bg-border", COLONNES[n],
      "[&>*:last-child:nth-child(odd)]:col-span-2 lg:[&>*:last-child:nth-child(odd)]:col-span-1", className)}>
      {children}
    </section>
  );
}

/** Une valeur de la bande : libellé, grand chiffre, précision. */
export function Chiffre({ libelle, valeur, detail, ton, vers }: {
  libelle: string; valeur: ReactNode; detail?: ReactNode; ton?: "danger" | "ok"; vers?: string;
}) {
  // « 2 597 500 FCFA » : le nombre en grand, l'unité en petit ; sur téléphone l'unité passe à la ligne plutôt que d'être coupée.
  const montant = typeof valeur === "string" && valeur.endsWith(`\u00a0${pays.devise}`) ? [valeur, valeur.slice(0, -pays.devise.length - 1), pays.devise] : null;
  const contenu = (
    <>
      <div className="text-[13px] text-muted-foreground md:text-sm">{libelle}</div>
      <div className={cn("flex flex-wrap items-baseline gap-x-1.5 font-heading text-[22px] font-bold leading-tight md:text-[30px]", ton === "danger" && "text-danger", ton === "ok" && "text-ok")}>
        {montant ? <><span className="whitespace-nowrap">{montant[1]}</span><span className="text-[0.58em] font-semibold">{montant[2]}</span></> : <span className="whitespace-nowrap">{valeur ?? "…"}</span>}
      </div>
      {detail ? <div className="text-[13px] text-muted-foreground">{detail}</div> : null}
    </>
  );
  const classes = "block min-w-0 bg-card px-3.5 py-3 md:px-[22px] md:py-[18px]";
  return vers ? <Link to={vers} className={cn(classes, "hover:bg-muted/60")}>{contenu}</Link> : <div className={classes}>{contenu}</div>;
}

/**
 * Ouverture d'un écran d'accueil. Sur téléphone : bande pleine largeur qui prolonge la barre du haut,
 * titre en blanc. Sur ordinateur : grand titre et une phrase d'explication.
 */
export function Ouverture({ titre, titreCourt, texte, children }: { titre: string; titreCourt?: string; texte?: ReactNode; children?: ReactNode }) {
  return (
    <div className="-mx-4 -mt-4 bg-sidebar px-5 pb-5 pt-1.5 text-sidebar-foreground md:mx-0 md:mt-0 md:bg-transparent md:p-0 md:text-muted-foreground">
      <h1 className="text-[28px] font-bold leading-[1.15] text-white md:text-[34px] md:text-foreground">
        {titreCourt ? <><span className="md:hidden">{titreCourt}</span><span className="hidden md:inline">{titre}</span></> : titre}
      </h1>
      {texte ? <p className="mt-1.5 max-w-[62ch]">{texte}</p> : null}
      {children ? <div className="mt-4 flex flex-wrap gap-2">{children}</div> : null}
    </div>
  );
}

/** Initiales d'un établissement : « Lycée Démo » → LD, « Institution Sainte-Marie » → SM. */
export function initialesEcole(nom: string) {
  const sansType = nom.replace(/^(École|Ecole|Lycée|Collège|Institution|Groupe scolaire|Complexe scolaire)\s+/i, "");
  const mots = (sansType.split(/[\s-]+/).filter((m) => m.length > 2).length > 1 ? sansType : nom).split(/[\s-]+/).filter((m) => m.length > 2);
  return (mots.length > 1 ? mots.slice(0, 2).map((m) => m[0]).join("") : (mots[0] ?? nom).slice(0, 2)).toUpperCase();
}
