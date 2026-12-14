// Notifications de l'application (Web Push) : gratuites, elles évitent un SMS quand le parent les a activées.
import { api, post, supprimer } from "./api";

const octets = (b64: string) => {
  const brut = atob((b64 + "=".repeat((4 - (b64.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(brut, (c) => c.charCodeAt(0));
};

export const pushPossible = () => typeof window !== "undefined" && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

export async function etatPush(): Promise<"indisponible" | "refuse" | "actif" | "inactif"> {
  if (!pushPossible()) return "indisponible";
  if (Notification.permission === "denied") return "refuse";
  const sw = await navigator.serviceWorker.getRegistration();
  return sw && (await sw.pushManager.getSubscription()) ? "actif" : "inactif";
}

export async function activerPush() {
  if (!pushPossible()) throw new Error("Ce navigateur ne gère pas les notifications. Sur iPhone, ajoutez d'abord l'application à l'écran d'accueil.");
  if ((await Notification.requestPermission()) !== "granted") throw new Error("Notifications refusées : autorisez-les dans les réglages du navigateur.");
  const sw = await navigator.serviceWorker.ready;
  const { cle_publique } = await api<{ cle_publique: string }>("/api/push");
  const abonnement = (await sw.pushManager.getSubscription())
    ?? (await sw.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: octets(cle_publique) }));
  await post("/api/push", abonnement.toJSON());
}

export async function desactiverPush() {
  const sw = await navigator.serviceWorker.getRegistration();
  const abonnement = await sw?.pushManager.getSubscription();
  if (!abonnement) return;
  await supprimer("/api/push", { endpoint: abonnement.endpoint }).catch(() => undefined);
  await abonnement.unsubscribe();
}
