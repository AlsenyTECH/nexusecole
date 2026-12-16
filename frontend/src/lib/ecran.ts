import { useSyncExternalStore } from "react";

// Même seuil que Tailwind (« md ») : en dessous, on est sur un téléphone.
const REQUETE = "(max-width: 767px)";

/** Vrai sur un écran de téléphone ; se met à jour si la fenêtre change de taille. */
export const useTelephone = () =>
  useSyncExternalStore(
    (prevenir) => {
      const m = window.matchMedia(REQUETE);
      m.addEventListener("change", prevenir);
      return () => m.removeEventListener("change", prevenir);
    },
    () => window.matchMedia(REQUETE).matches,
  );
