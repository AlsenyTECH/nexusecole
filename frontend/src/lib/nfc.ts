/**
 * Lecture et écriture des cartes sans contact (NFC) depuis le navigateur.
 * Disponible sur Chrome pour Android, en HTTPS. Ailleurs, un lecteur USB branché à l'ordinateur tape le
 * numéro de la puce dans le champ « N° de carte » comme le ferait un clavier.
 */
type Enregistrement = { recordType: string; data?: DataView; encoding?: string };
type Lecture = { serialNumber: string; message: { records: Enregistrement[] } };
type Lecteur = {
  scan: (o?: { signal?: AbortSignal }) => Promise<void>;
  write: (m: { records: { recordType: string; data: string }[] }, o?: { signal?: AbortSignal; overwrite?: boolean }) => Promise<void>;
  onreading: ((e: Lecture) => void) | null;
  onreadingerror: (() => void) | null;
};
declare global { interface Window { NDEFReader?: new () => Lecteur } }

export const nfcDisponible = () => typeof window !== "undefined" && "NDEFReader" in window;

export type PuceLue = { serie: string; texte: string };

function texteDe(e: Lecture) {
  for (const r of e.message.records) {
    if (r.recordType === "text" && r.data) return new TextDecoder(r.encoding || "utf-8").decode(r.data);
  }
  return "";
}

/** Écoute les cartes présentées jusqu'à l'arrêt du signal. Rejette si le téléphone refuse le NFC. */
export async function ecouterNfc(surLecture: (p: PuceLue) => void, signal: AbortSignal, surErreur?: () => void) {
  if (!window.NDEFReader) throw new Error("Ce navigateur ne lit pas les cartes sans contact.");
  const lecteur = new window.NDEFReader();
  lecteur.onreading = (e) => surLecture({ serie: e.serialNumber || "", texte: texteDe(e) });
  lecteur.onreadingerror = () => surErreur?.();
  await lecteur.scan({ signal });
}

/** Ce qu'on envoie au serveur : le jeton signé lu sur la puce (s'il y en a un) et sa série. */
export function texteDeControle(p: PuceLue) {
  if (p.texte && p.serie) return `${p.texte}|NFC:${p.serie}`;
  return p.texte || `NFC:${p.serie}`;
}

/** Écrit le jeton signé de la carte sur la puce présentée (même contenu que le QR code). */
export async function ecrireNfc(jeton: string, signal?: AbortSignal) {
  if (!window.NDEFReader) throw new Error("Ce navigateur n'écrit pas les cartes sans contact.");
  await new window.NDEFReader().write({ records: [{ recordType: "text", data: jeton }] }, { signal, overwrite: true });
}
