/**
 * File d'attente hors ligne : une saisie faite sans réseau (appel, notes) est gardée sur l'appareil
 * puis envoyée dès que la connexion revient. Chaque envoi est rattaché à son auteur : si quelqu'un
 * d'autre se connecte sur l'appareil, il n'envoie jamais la saisie d'un collègue.
 */
import { useSyncExternalStore } from "react";
import { ErreurApi, estPanneReseau, post } from "./api";
import { espace } from "./ecole";

export type EnAttente = { id: string; chemin: string; corps: unknown; libelle: string; auteur: number; cree_le: string; erreur?: string };

const CLE = `nexus.file.${espace.code ?? "hote"}`;
const abonnes = new Set<() => void>();
let instantane: EnAttente[] = lire();

function lire(): EnAttente[] {
  try { return JSON.parse(localStorage.getItem(CLE) || "[]"); } catch { return []; }
}
function ecrire(file: EnAttente[]) {
  instantane = file;
  try { localStorage.setItem(CLE, JSON.stringify(file)); } catch { /* stockage plein */ }
  abonnes.forEach((f) => f());
}

export function useFileAttente(auteur?: number) {
  const file = useSyncExternalStore((f) => { abonnes.add(f); return () => abonnes.delete(f); }, () => instantane);
  return auteur == null ? [] : file.filter((x) => x.auteur === auteur);
}

/**
 * Envoie tout de suite ; en cas de panne réseau, met en file et renvoie null.
 * Une saisie plus récente sur le même objet (même `cle`) remplace la précédente.
 */
export async function envoyerOuGarder<T>(chemin: string, corps: unknown, libelle: string, auteur: number, cle?: string): Promise<T | null> {
  try {
    return await post<T>(chemin, corps);
  } catch (e) {
    if (!estPanneReseau(e)) throw e;
    const id = cle ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`;
    ecrire([...instantane.filter((x) => x.id !== id), { id, chemin, corps, libelle, auteur, cree_le: new Date().toISOString() }]);
    return null;
  }
}

let enCours = false;
/** Envoie la file dans l'ordre. Renvoie le nombre d'envois réussis. */
export async function synchroniser(auteur: number): Promise<number> {
  if (enCours) return 0;
  enCours = true;
  let ok = 0;
  try {
    for (const x of instantane.filter((y) => y.auteur === auteur && !y.erreur)) {
      try {
        await post(x.chemin, x.corps);
        ecrire(instantane.filter((y) => y.id !== x.id));
        ok++;
      } catch (e) {
        if (estPanneReseau(e)) break; // toujours hors ligne : on réessaiera
        // Refus du serveur (période verrouillée, droits…) : on garde la saisie, signalée, pour qu'elle ne se perde pas.
        ecrire(instantane.map((y) => (y.id === x.id ? { ...y, erreur: e instanceof ErreurApi ? e.message : String(e) } : y)));
      }
    }
  } finally {
    enCours = false;
  }
  return ok;
}

export const retirer = (id: string) => ecrire(instantane.filter((x) => x.id !== id));
