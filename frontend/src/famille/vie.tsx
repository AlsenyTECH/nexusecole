import { useEffect, useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { Award, Bell, BellOff, BellRing, DoorOpen, HeartPulse, KeyRound } from "lucide-react";
import { toast } from "sonner";
import { Avatar, Champ, EnTete, Indicateur, Liste, Pastille, Section } from "@/components/design";
import { AlerteSante } from "@/components/VieScolaire";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { api, messageErreur, post, supprimer } from "@/lib/api";
import { aujourdhui, date, dateHeure } from "@/lib/format";
import { activerPush, desactiverPush, etatPush } from "@/lib/push";
import { useRafraichir } from "@/lib/requetes";
import { cn } from "@/lib/utils";

type Sorties = {
  peut_creer_un_code: boolean; sortie_autonome: boolean;
  responsables: { nom: string; lien: string }[];
  personnes: { id: number; nom: string; lien: string; photo: string | null; valable_jusqu: string | null }[];
  codes: { id: number; porteur: string; lien: string; jour: string; utilise_le: string | null }[];
  remises: { id: number; le: string; mode: string; mode_libelle: string; remis_a: string; lien: string }[];
};

export function OngletSorties({ id, prenom }: { id: number; prenom: string }) {
  const rafraichir = useRafraichir();
  const { data } = useQuery({ queryKey: ["famille", id, "sorties"], queryFn: () => api<Sorties>(`/api/famille/enfants/${id}/sorties`) });
  const [f, setF] = useState({ porteur: "", lien: "", jour: aujourdhui() });
  const [code, setCode] = useState<{ code: string; porteur: string; jour: string } | null>(null);
  const [envoi, setEnvoi] = useState(false);
  if (!data) return <p className="text-muted-foreground">Chargement…</p>;

  async function creer(e: FormEvent) {
    e.preventDefault();
    setEnvoi(true);
    try {
      setCode(await post<{ code: string; porteur: string; jour: string }>(`/api/famille/enfants/${id}/codes-sortie`, f));
      setF({ porteur: "", lien: "", jour: aujourdhui() });
      rafraichir("famille");
    } catch (err) { toast.error(messageErreur(err)); } finally { setEnvoi(false); }
  }
  async function annuler(c: number) {
    try { await supprimer(`/api/famille/enfants/${id}/codes-sortie/${c}`); toast.success("Code annulé"); rafraichir("famille"); } catch (err) { toast.error(messageErreur(err)); }
  }
  const message = code ? `Code pour récupérer ${prenom} à l'école le ${date(code.jour)} : ${code.code}. À donner au surveillant du portail. Ne le transmettez à personne d'autre.` : "";

  return (
    <div className="space-y-6">
      {data.peut_creer_un_code ? (
        <Section titre="Quelqu'un d'autre vient chercher mon enfant">
          {code ? (
            <div className="space-y-3 rounded-xl border border-primary/40 bg-card p-4 text-center shadow-carte">
              <p className="text-sm text-muted-foreground">Code à usage unique pour <b>{code.porteur}</b>, valable le {date(code.jour)}. Il ne sera plus affiché.</p>
              <div className="chiffres select-all text-4xl font-bold tracking-[0.3em]">{code.code}</div>
              <div className="flex flex-wrap justify-center gap-2">
                <Button asChild><a href={`https://wa.me/?text=${encodeURIComponent(message)}`} target="_blank" rel="noreferrer">Envoyer par WhatsApp</a></Button>
                <Button variant="secondary" onClick={() => setCode(null)}>Terminé</Button>
              </div>
            </div>
          ) : (
            <form onSubmit={creer} className="grid gap-3 rounded-xl border border-border/80 bg-card p-4 shadow-carte sm:grid-cols-3">
              <Champ label="Qui vient ?"><Input required value={f.porteur} onChange={(e) => setF({ ...f, porteur: e.target.value })} placeholder="Nom de la personne" /></Champ>
              <Champ label="Lien"><Input value={f.lien} onChange={(e) => setF({ ...f, lien: e.target.value })} placeholder="Oncle, voisine…" /></Champ>
              <Champ label="Quel jour ?"><Input type="date" min={aujourdhui()} value={f.jour} onChange={(e) => setF({ ...f, jour: e.target.value })} /></Champ>
              <div className="sm:col-span-3"><Button type="submit" disabled={envoi}><KeyRound /> Créer un code de sortie</Button></div>
            </form>
          )}
          {data.codes.length ? (
            <Liste className="mt-3">
              {data.codes.map((c) => (
                <div key={c.id} className="flex flex-wrap items-center gap-3 px-4 py-2.5 text-sm">
                  <div className="min-w-0 flex-1"><span className="font-medium">{c.porteur}</span> <span className="text-muted-foreground">{c.lien ? `· ${c.lien} ` : ""}· {date(c.jour)}</span></div>
                  {c.utilise_le ? <Pastille ton="vert">Utilisé</Pastille> : <><Pastille ton="or">En attente</Pastille><Button size="sm" variant="ghost" className="text-destructive" onClick={() => annuler(c.id)}>Annuler</Button></>}
                </div>
              ))}
            </Liste>
          ) : null}
        </Section>
      ) : null}
      <Section titre="Personnes autorisées">
        <Liste>
          {data.responsables.map((r) => (
            <div key={r.nom} className="flex items-center gap-3 px-4 py-2.5 text-sm"><Avatar prenom={r.nom} nom="" /><span className="flex-1 font-medium">{r.nom}</span><span className="text-muted-foreground">{r.lien}</span></div>
          ))}
          {data.personnes.map((p) => (
            <div key={p.id} className="flex items-center gap-3 px-4 py-2.5 text-sm">
              {p.photo ? <img src={p.photo} alt="" className="size-10 rounded-lg object-cover" /> : <Avatar prenom={p.nom} nom="" />}
              <span className="flex-1 font-medium">{p.nom}</span><span className="text-muted-foreground">{p.lien}{p.valable_jusqu ? ` · jusqu'au ${date(p.valable_jusqu)}` : ""}</span>
            </div>
          ))}
        </Liste>
        <p className="mt-2 text-xs text-muted-foreground">{data.sortie_autonome ? `${prenom} est autorisé à quitter l'école seul. ` : ""}Pour ajouter ou retirer une personne de façon durable, adressez-vous au secrétariat.</p>
      </Section>
      <Section titre="Dernières sorties">
        {data.remises.length ? (
          <Liste>
            {data.remises.map((r) => (
              <div key={r.id} className="flex items-center gap-3 px-4 py-2.5 text-sm">
                <DoorOpen className="size-4 text-muted-foreground" />
                <span className="flex-1">{r.remis_a ? <>Remis à <b>{r.remis_a}</b>{r.lien ? ` (${r.lien.toLowerCase()})` : ""}</> : "Sortie autonome"}</span>
                <span className="text-xs text-muted-foreground">{dateHeure(r.le)}</span>
              </div>
            ))}
          </Liste>
        ) : <p className="text-sm text-muted-foreground">Aucune sortie enregistrée pour l'instant.</p>}
      </Section>
    </div>
  );
}

type Sante = {
  niveau: "aucun" | "surveiller" | "vital"; alerte: string; groupe_sanguin: string; allergies: string; maladies: string; traitements: string;
  conduite: string; medecin: string; contact_urgence: string; maj_le: string | null; anciennes_notes: string;
  visites: { le: string; motif: string; soins: string; suite: string }[];
};

export function OngletSante({ id }: { id: number }) {
  const { data } = useQuery({ queryKey: ["famille", id, "sante"], queryFn: () => api<Sante>(`/api/famille/enfants/${id}/sante`) });
  if (!data) return <p className="text-muted-foreground">Chargement…</p>;
  const lignes = ([["Groupe sanguin", data.groupe_sanguin], ["Allergies", data.allergies], ["Maladies chroniques", data.maladies],
    ["Traitements", data.traitements], ["En cas de crise", data.conduite], ["Médecin traitant", data.medecin],
    ["À prévenir en urgence", data.contact_urgence], ["Autres notes", data.anciennes_notes]] as [string, string][]).filter(([, v]) => v);
  return (
    <div className="space-y-6">
      {data.niveau !== "aucun" ? <AlerteSante alerte={{ niveau: data.niveau, texte: data.alerte }} /> : null}
      <Section titre="Ce que l'école sait de sa santé">
        {lignes.length ? (
          <dl className="grid gap-x-4 gap-y-2 rounded-xl border border-border/80 bg-card p-4 text-sm shadow-carte sm:grid-cols-[auto_1fr]">
            {lignes.map(([l, v]) => <div key={l} className="contents"><dt className="text-muted-foreground">{l}</dt><dd className="whitespace-pre-line">{v}</dd></div>)}
          </dl>
        ) : <EmptyState icon={HeartPulse} title="Aucune information médicale" description="Allergie, asthme, drépanocytose, traitement à prendre à l'école : signalez-le au secrétariat." />}
        <p className="mt-2 text-xs text-muted-foreground">Ces informations sont chiffrées et réservées aux personnes habilitées. Pour les corriger, contactez le secrétariat.</p>
      </Section>
      {data.visites.length ? (
        <Section titre="Passages à l'infirmerie">
          <Liste>
            {data.visites.map((v, i) => (
              <div key={i} className="px-4 py-2.5 text-sm">
                <div className="font-medium">{v.motif} <span className="text-xs font-normal text-muted-foreground">· {dateHeure(v.le)}</span></div>
                <div className="text-xs text-muted-foreground">{[v.soins, v.suite].filter(Boolean).join(" · ")}</div>
              </div>
            ))}
          </Liste>
        </Section>
      ) : null}
    </div>
  );
}

type Vie = { points: number; incidents: number; merites: number; faits: { date: string; nature: string; points: number; description: string; categorie: string; sanction: string }[] } | null;

export function OngletVieScolaire({ id }: { id: number }) {
  const { data } = useQuery({ queryKey: ["famille", id, "vie-scolaire"], queryFn: () => api<Vie>(`/api/famille/enfants/${id}/vie-scolaire`) });
  if (!data) return <p className="text-muted-foreground">Chargement…</p>;
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-3">
        <Indicateur icone={Award} valeur={String(data.merites)} libelle="Mérites" ton="vert" />
        <Indicateur icone={Bell} valeur={String(data.incidents)} libelle="Incidents" ton="or" />
      </div>
      {data.faits.length ? (
        <Liste>
          {data.faits.map((f, i) => (
            <div key={i} className="flex flex-wrap items-start gap-3 px-4 py-3 text-sm">
              <div className="min-w-0 flex-1">
                <div className="font-medium">{f.categorie} <span className="text-xs font-normal text-muted-foreground">· {date(f.date)}</span></div>
                {f.description ? <p className="text-muted-foreground">{f.description}</p> : null}
                {f.sanction ? <p className="text-xs text-muted-foreground">Sanction : {f.sanction.toLowerCase()}</p> : null}
              </div>
              <Pastille ton={f.nature === "merite" ? "vert" : "or"}>{f.nature === "merite" ? "Mérite" : "Incident"}</Pastille>
            </div>
          ))}
        </Liste>
      ) : <EmptyState icon={Award} title="Rien à signaler" description="Ni incident ni mérite cette année pour l'instant." />}
    </div>
  );
}

export type NotificationsT = { non_lus: number; messages: { id: number; type: string; type_libelle: string; texte: string; eleve_prenom: string; urgent: boolean; cree_le: string; lu: boolean }[] };

/** Messages de l'école. Les ouvrir ici les marque comme lus : l'école n'a alors pas besoin d'envoyer un SMS. */
export function Notifications() {
  const rafraichir = useRafraichir();
  const { data } = useQuery({ queryKey: ["famille", "notifications"], queryFn: () => api<NotificationsT>("/api/famille/notifications") });
  const [etat, setEtat] = useState<Awaited<ReturnType<typeof etatPush>>>("inactif");
  useEffect(() => { etatPush().then(setEtat); }, []);
  useEffect(() => {
    if (!data?.non_lus) return;
    const t = setTimeout(() => post("/api/famille/notifications").then(() => rafraichir("famille")).catch(() => undefined), 2500);
    return () => clearTimeout(t);
  }, [data?.non_lus]); // eslint-disable-line react-hooks/exhaustive-deps

  async function basculer() {
    try {
      if (etat === "actif") { await desactiverPush(); toast.success("Notifications désactivées sur cet appareil"); }
      else { await activerPush(); toast.success("Notifications activées : vous serez prévenu ici, sans SMS"); }
    } catch (e) { toast.error(messageErreur(e)); }
    setEtat(await etatPush());
  }

  return (
    <div className="space-y-6">
      <EnTete titre="Notifications" sousTitre="Sorties, infirmerie, absences, paiements : tout ce que l'école vous envoie." />
      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-border/80 bg-card p-4 shadow-carte">
        {etat === "actif" ? <BellRing className="size-6 text-primary" /> : <BellOff className="size-6 text-muted-foreground" />}
        <div className="min-w-0 flex-1 text-sm">
          <div className="font-semibold">{etat === "actif" ? "Notifications activées sur cet appareil" : "Recevoir les alertes sur ce téléphone"}</div>
          <p className="text-muted-foreground">{etat === "indisponible" ? "Ce navigateur ne les gère pas. Sur iPhone, ajoutez d'abord l'application à l'écran d'accueil."
            : etat === "refuse" ? "Vous les avez bloquées : autorisez-les dans les réglages du navigateur."
            : "Gratuit et immédiat, même quand l'application est fermée. Sans cela, l'école vous écrit par WhatsApp ou SMS."}</p>
        </div>
        {etat === "actif" || etat === "inactif" ? <Button variant={etat === "actif" ? "secondary" : "default"} onClick={basculer}>{etat === "actif" ? "Désactiver" : "Activer"}</Button> : null}
      </div>
      {data?.messages.length ? (
        <Liste>
          {data.messages.map((m) => (
            <div key={m.id} className={cn("px-4 py-3 text-sm", !m.lu && "bg-primary/5")}>
              <div className="mb-1 flex flex-wrap items-center gap-2">
                <Pastille ton={m.urgent ? "rouge" : m.type === "sortie" ? "bleu" : m.type === "sante" ? "or" : "gris"}>{m.type_libelle}</Pastille>
                <span className="text-xs text-muted-foreground">{m.eleve_prenom} · {dateHeure(m.cree_le)}</span>
                {!m.lu ? <span className="size-2 rounded-full bg-primary" aria-label="Non lu" /> : null}
              </div>
              <p className="whitespace-pre-line">{m.texte}</p>
            </div>
          ))}
        </Liste>
      ) : data ? <EmptyState icon={Bell} title="Aucun message" description="Les messages de l'école apparaîtront ici." /> : null}
    </div>
  );
}
