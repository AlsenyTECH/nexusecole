// Thèmes de l'interface.
// Quatre thèmes prêts à l'emploi (Émeraude, Indigo, Bissap, Ardoise) et, pour une école qui tient à ses
// propres couleurs, une palette calculée à partir de ses deux teintes (marque blanche).
// Chaque thème a sa version sombre : celle d'Émeraude est le thème « Nuit ».

type RGB = [number, number, number];

const versRGB = (hex: string): RGB => {
  const h = hex.replace("#", "");
  const n = parseInt(h.length === 3 ? h.split("").map((c) => c + c).join("") : h, 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
};
const versHex = ([r, g, b]: RGB) => "#" + [r, g, b].map((v) => Math.round(v).toString(16).padStart(2, "0")).join("");
/** Mélange `a` avec `b` : t = 0 → a, t = 1 → b. */
const melange = (a: string, b: string, t: number) => {
  const [x, y] = [versRGB(a), versRGB(b)];
  return versHex([0, 1, 2].map((i) => x[i] + (y[i] - x[i]) * t) as RGB);
};
const luminance = (hex: string) => {
  const c = versRGB(hex).map((v) => {
    const s = v / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
};

const NOIR = "#000000";
const BLANC = "#ffffff";
const valide = (hex?: string) => !!hex && /^#[0-9a-f]{6}$/i.test(hex);

/** Les douze teintes qui suffisent à décrire un thème clair. */
type Palette = {
  fond: string; doux: string; encre: string; discret: string; filet: string;
  marque: string; teinte: string; encreTeinte: string; accent: string; surAccent: string;
  barre: string; texteBarre: string;
};
export type Theme = { code: string; nom: string; primaire: string; secondaire: string; palette: Palette };

export const THEMES: Theme[] = [
  { code: "emeraude", nom: "Émeraude", primaire: "#0b6b55", secondaire: "#f0a93a", palette: {
    fond: "#f4f6f3", doux: "#edf1ee", encre: "#15231f", discret: "#56645f", filet: "#dce3df",
    marque: "#0b6b55", teinte: "#ddefe8", encreTeinte: "#084c3d", accent: "#f0a93a", surAccent: "#3b2a05",
    barre: "#0a2e27", texteBarre: "#cfe3dc" } },
  { code: "indigo", nom: "Indigo", primaire: "#2f3a9e", secondaire: "#f2b23e", palette: {
    fond: "#f4f5fa", doux: "#eceef6", encre: "#171a33", discret: "#585d78", filet: "#daddea",
    marque: "#2f3a9e", teinte: "#e1e4f8", encreTeinte: "#232b78", accent: "#f2b23e", surAccent: "#3b2a05",
    barre: "#15183f", texteBarre: "#d5d8f2" } },
  { code: "bissap", nom: "Bissap", primaire: "#8e1d43", secondaire: "#e9b44c", palette: {
    fond: "#f8f4f5", doux: "#f2eaec", encre: "#2a1219", discret: "#6b5559", filet: "#e6d9dc",
    marque: "#8e1d43", teinte: "#f6dfe6", encreTeinte: "#6b1432", accent: "#e9b44c", surAccent: "#3b2a05",
    barre: "#3a0e1d", texteBarre: "#f0d5dd" } },
  { code: "ardoise", nom: "Ardoise", primaire: "#27323b", secondaire: "#3cc4b4", palette: {
    fond: "#f3f4f5", doux: "#eaecee", encre: "#1b2126", discret: "#57616a", filet: "#d9dde1",
    marque: "#27323b", teinte: "#e3e8ec", encreTeinte: "#1b2126", accent: "#3cc4b4", surAccent: "#06322d",
    barre: "#151b20", texteBarre: "#d3dae0" } },
];

// Couleurs par défaut des écoles créées avant les thèmes : elles passent au thème Émeraude.
const ANCIEN_DEFAUT = ["#0f766e", "#f59e0b"];

/** Le thème prêt à l'emploi qui correspond à ces deux couleurs, sinon `null` (couleurs sur mesure). */
export function themeDe(primaire?: string, secondaire?: string): Theme | null {
  const [p, s] = [(primaire || ANCIEN_DEFAUT[0]).toLowerCase(), (secondaire || ANCIEN_DEFAUT[1]).toLowerCase()];
  if (p === ANCIEN_DEFAUT[0] && s === ANCIEN_DEFAUT[1]) return THEMES[0];
  return THEMES.find((t) => t.primaire === p && t.secondaire === s) ?? null;
}

/** Palette calculée pour une école qui garde ses propres couleurs. */
function paletteSurMesure(primaire: string, secondaire: string): Palette {
  // Une couleur très claire (jaune…) est assombrie pour rester lisible sur fond blanc.
  const marque = luminance(primaire) > 0.45 ? melange(primaire, NOIR, 0.35) : primaire;
  const barre = melange(marque, NOIR, 0.78);
  return {
    fond: melange("#f5f6f5", marque, 0.03), doux: melange("#edefee", marque, 0.05), encre: melange("#171b1a", marque, 0.12),
    discret: melange("#5a6361", marque, 0.08), filet: melange("#dde1df", marque, 0.06),
    marque, teinte: melange(marque, BLANC, 0.86), encreTeinte: melange(marque, NOIR, 0.35),
    accent: secondaire, surAccent: luminance(secondaire) > 0.35 ? melange(secondaire, NOIR, 0.78) : BLANC,
    barre, texteBarre: melange(barre, BLANC, 0.8),
  };
}

function variablesClaires(c: Palette): Record<string, string> {
  return {
    "--background": c.fond, "--foreground": c.encre, "--card-foreground": c.encre, "--popover-foreground": c.encre,
    "--secondary": c.doux, "--secondary-foreground": c.encre, "--muted": c.doux, "--muted-foreground": c.discret,
    "--border": c.filet, "--input": melange(c.filet, c.encre, 0.08),
    "--primary": c.marque, "--primary-hover": melange(c.marque, NOIR, 0.15), "--primary-foreground": BLANC,
    "--primary-soft": c.teinte, "--accent": c.teinte, "--accent-foreground": c.encreTeinte, "--ring": c.marque,
    "--sidebar": c.barre, "--sidebar-foreground": c.texteBarre, "--sidebar-muted": melange(c.texteBarre, c.barre, 0.4),
    "--sidebar-active": melange(c.barre, BLANC, 0.12), "--sidebar-border": melange(c.barre, BLANC, 0.14),
    "--marque": c.accent, "--marque-clair": melange(c.accent, BLANC, 0.3), "--marque-foreground": c.surAccent,
    "--degrade-1": c.marque, "--degrade-2": melange(c.marque, c.barre, 0.5), "--degrade-3": c.barre,
    "--voile": `${c.barre}66`,
  };
}

/** Version sombre : les surfaces de « Nuit », légèrement teintées par la couleur de l'école. */
function variablesSombres(c: Palette): Record<string, string> {
  const t = (neutre: string) => melange(neutre, c.barre, 0.35);
  const clair = melange(c.marque, BLANC, luminance(c.marque) < 0.08 ? 0.55 : 0.42);
  return {
    "--background": t("#0f1414"), "--card": t("#171d1d"), "--popover": t("#1b2222"),
    "--secondary": t("#1e2626"), "--muted": t("#1e2626"), "--border": t("#2b3636"), "--input": t("#364343"),
    "--primary": clair, "--primary-hover": melange(clair, BLANC, 0.25), "--primary-foreground": melange(c.marque, NOIR, 0.8),
    "--primary-soft": melange(c.marque, t("#0f1414"), 0.6), "--accent": melange(c.marque, t("#0f1414"), 0.6),
    "--accent-foreground": melange(c.marque, BLANC, 0.72), "--ring": clair,
    "--sidebar": t("#0a0f0e"), "--sidebar-active": t("#1c2524"), "--sidebar-border": t("#232d2c"),
    "--marque": c.accent, "--marque-foreground": c.surAccent,
  };
}

const enCss = (vars: Record<string, string>) => Object.entries(vars).map(([k, v]) => `${k}:${v}`).join(";");

/** Applique à toute l'interface le thème (ou les deux couleurs) de l'école. */
export function appliquerCouleurs(primaire?: string, secondaire?: string) {
  const theme = themeDe(primaire, secondaire);
  let style = document.getElementById("couleurs-ecole");
  if (!style) {
    style = document.createElement("style");
    style.id = "couleurs-ecole";
    document.head.appendChild(style);
  }
  const palette = theme?.palette
    ?? paletteSurMesure(valide(primaire) ? primaire! : THEMES[0].primaire, valide(secondaire) ? secondaire! : THEMES[0].secondaire);
  // Émeraude : le clair et le sombre (« Nuit ») sont déjà écrits dans index.css, rien à remplacer.
  style.textContent = theme?.code === "emeraude" ? ""
    : `:root{${enCss(variablesClaires(palette))}} :root[data-mode="sombre"]{${enCss(variablesSombres(palette))}}`
      // Les documents imprimables restent clairs, aux couleurs de l'école.
      + ` :root[data-mode="sombre"] .clair{--primary:${palette.marque};--primary-soft:${palette.teinte};--accent-foreground:${palette.encreTeinte}}`;
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", palette.barre);
}
