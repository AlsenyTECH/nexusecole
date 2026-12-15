import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Check, ClipboardCopy, GraduationCap, Inbox, PhoneCall, UserPlus } from "lucide-react";
import { toast } from "sonner";
import { Champ, Choix, EnTete, Liste, Pastille, Section, Squelette } from "@/components/design";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { api, messageErreur, patch, post, remplacer } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { date, dateHeure } from "@/lib/format";
import { lienWhatsApp, useRafraichir } from "@/lib/requetes";
import { cn } from "@/lib/utils";

type Statut = "nouvelle" | "contactee" | "acceptee" | "attente" | "refusee" | "inscrite";
type Candidature = {
  id: number; code: string; prenom: string; nom: string; sexe: string; date_naissance: string | null; niveau: string; ecole_origine: string;
  parent_nom: string; parent_telephone: string; parent_email: string; message: string; statut: Statut; statut_libelle: string;
  note: string; reponse: string; cree_le: string; eleve: number | null; traitee_par: string;
};
type Donnees = { reglages: { ouvertes: boolean; message: string; niveaux_proposes: string[] }; compte: Record<Statut, number>; candidatures: Candidature[] };

const TONS: Record<Statut, "bleu" | "or" | "vert" | "gris" | "rouge"> = { nouvelle: "bleu", contactee: "or", acceptee: "vert", attente: "gris", refusee: "rouge", inscrite: "vert" };
const FILTRES: [Statut | "", string][] = [["", "Toutes"], ["nouvelle", "Nouvelles"], ["contactee", "Contactées"], ["acceptee", "Acceptées"], ["attente", "Liste d'attente"], ["inscrite", "Dossiers créés"], ["refusee", "Refusées"]];
const ZONE = "min-h-20 w-full rounded-lg border border-input bg-card px-3 py-2 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/50";

/** Préinscriptions reçues en ligne : ouvrir la page publique, rappeler les familles, créer les dossiers. */
export function Admissions() {
  const { peut } = useAuth();
  const [filtre, setFiltre] = useState<Statut | "">("");
  const { data } = useQuery({ queryKey: ["admissions", filtre], queryFn: () => api<Donnees>(`/api/admissions${filtre ? `?statut=${filtre}` : ""}`) });
  const rafraichir = useRafraichir();
  const [fiche, setFiche] = useState<Candidature | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const adresse = `${window.location.origin}/preinscription`;

  const agir = async (fn: () => Promise<unknown>, ok: string) => {
    try { await fn(); toast.success(ok); rafraichir("admissions"); return true; } catch (e) { toast.error(messageErreur(e)); return false; }
  };
  if (!data) return <Squelette lignes={5} />;
  const r = data.reglages;
  return (
    <div className="space-y-6">
      <EnTete titre="Préinscriptions" sousTitre="Les familles déposent leur demande depuis leur téléphone ; vous les rappelez, puis vous créez le dossier en un geste." />
      <div className="space-y-3 rounded-2xl border border-border/80 bg-card p-4 shadow-carte">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="font-semibold">Page publique de préinscription</p>
            <p className="text-sm text-muted-foreground">{r.ouvertes ? "Ouverte : les demandes arrivent ici." : "Fermée : la page indique de contacter le secrétariat."}</p>
          </div>
          <Switch checked={r.ouvertes} onCheckedChange={(v) => agir(() => remplacer("/api/admissions", { ouvertes: v }), v ? "Préinscriptions ouvertes." : "Préinscriptions fermées.")} aria-label="Ouvrir les préinscriptions" />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <code className="min-w-0 flex-1 truncate rounded-lg bg-muted px-3 py-2 text-sm">{adresse}</code>
          <Button size="sm" variant="secondary" onClick={() => navigator.clipboard?.writeText(adresse).then(() => toast.success("Adresse copiée : collez-la sur WhatsApp, Facebook ou une affiche."))}><ClipboardCopy /> Copier</Button>
          <Button size="sm" variant="ghost" onClick={() => setMessage(r.message)}>Texte d'accueil</Button>
        </div>
        <p className="text-xs text-muted-foreground">Classes proposées : {r.niveaux_proposes.join(", ") || "aucune (créez les classes de l'année)"}.</p>
      </div>
      <nav className="-mx-4 flex gap-1 overflow-x-auto px-4 md:mx-0 md:px-0" aria-label="Filtrer">
        {FILTRES.map(([v, l]) => (
          <button key={v} type="button" onClick={() => setFiltre(v)} aria-current={filtre === v ? "page" : undefined}
            className={cn("inline-flex shrink-0 items-center gap-1.5 rounded-full border px-3.5 py-1.5 text-sm font-medium transition-colors",
              filtre === v ? "border-primary bg-primary text-primary-foreground" : "border-border bg-card text-muted-foreground hover:text-foreground")}>
            {l}{v ? <span className="tabular-nums opacity-80">{data.compte[v]}</span> : null}
          </button>
        ))}
      </nav>
      {!data.candidatures.length ? <EmptyState icon={Inbox} title="Aucune demande" description={r.ouvertes ? "Partagez l'adresse de la page aux familles : les demandes apparaîtront ici." : "Ouvrez la page publique pour recevoir des demandes."} />
        : (
          <Liste>
            {data.candidatures.map((c) => (
              <button key={c.id} type="button" onClick={() => setFiche(c)} className="flex w-full flex-wrap items-center gap-3 p-4 text-left transition-colors hover:bg-muted/50">
                <span className="min-w-0 flex-1">
                  <span className="block font-semibold">{c.prenom} {c.nom} <span className="font-normal text-muted-foreground">· {c.niveau}</span></span>
                  <span className="block truncate text-sm text-muted-foreground">{c.parent_nom} · {c.parent_telephone} · reçue le {date(c.cree_le)}</span>
                </span>
                <Pastille ton={TONS[c.statut]}>{c.statut_libelle}</Pastille>
              </button>
            ))}
          </Liste>
        )}

      <Dialog open={fiche !== null} onOpenChange={(o) => !o && setFiche(null)}>
        <DialogContent>
          {fiche ? <Fiche c={fiche} peutCreer={peut("eleves.gerer")} agir={agir} fermer={() => setFiche(null)} /> : null}
        </DialogContent>
      </Dialog>
      <Dialog open={message !== null} onOpenChange={(o) => !o && setMessage(null)}>
        <DialogContent>
          <DialogHeader><DialogTitle>Texte d'accueil de la page</DialogTitle><DialogDescription>Pièces à prévoir, dates, test d'entrée, frais de dossier…</DialogDescription></DialogHeader>
          <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); agir(() => remplacer("/api/admissions", { message }), "Texte enregistré.").then((ok) => ok && setMessage(null)); }}>
            <textarea className={ZONE} maxLength={300} value={message ?? ""} onChange={(e) => setMessage(e.target.value)} />
            <DialogFooter><Button type="button" variant="secondary" onClick={() => setMessage(null)}>Annuler</Button><Button type="submit">Enregistrer</Button></DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function Fiche({ c, peutCreer, agir, fermer }: { c: Candidature; peutCreer: boolean; agir: (fn: () => Promise<unknown>, ok: string) => Promise<boolean>; fermer: () => void }) {
  const [f, setF] = useState({ statut: c.statut, note: c.note, reponse: c.reponse });
  const close = c.statut === "inscrite";
  async function enregistrer(e: FormEvent) {
    e.preventDefault();
    if (await agir(() => patch(`/api/admissions/${c.id}`, f), "Demande mise à jour.")) fermer();
  }
  return (
    <>
      <DialogHeader>
        <DialogTitle>{c.prenom} {c.nom} · {c.niveau}</DialogTitle>
        <DialogDescription>Demande {c.code} reçue le {dateHeure(c.cree_le)}{c.traitee_par ? ` · suivie par ${c.traitee_par}` : ""}</DialogDescription>
      </DialogHeader>
      <form onSubmit={enregistrer} className="space-y-4">
        <dl className="grid gap-x-4 gap-y-1.5 text-sm sm:grid-cols-2">
          <div><dt className="text-muted-foreground">Enfant</dt><dd>{c.sexe === "F" ? "Fille" : "Garçon"}{c.date_naissance ? `, né${c.sexe === "F" ? "e" : ""} le ${date(c.date_naissance)}` : ""}</dd></div>
          <div><dt className="text-muted-foreground">École d'origine</dt><dd>{c.ecole_origine || "Non indiquée"}</dd></div>
          <div><dt className="text-muted-foreground">Parent</dt><dd>{c.parent_nom}</dd></div>
          <div><dt className="text-muted-foreground">Téléphone</dt><dd className="flex items-center gap-2">{c.parent_telephone}
            <a className="text-primary underline-offset-2 hover:underline" href={`tel:${c.parent_telephone}`}><PhoneCall className="inline size-3.5" /> Appeler</a>
            <a className="text-primary underline-offset-2 hover:underline" target="_blank" rel="noreferrer" href={lienWhatsApp(c.parent_telephone, `Bonjour, nous avons bien reçu la demande de préinscription de ${c.prenom}.`) ?? undefined}>WhatsApp</a></dd></div>
        </dl>
        {c.message ? <p className="rounded-lg bg-muted/60 px-3 py-2 text-sm">« {c.message} »</p> : null}
        {close ? (
          <p className="flex items-center gap-2 text-sm"><Check className="size-4 text-primary" /> Dossier créé. {c.eleve ? <Link className="font-medium text-primary underline-offset-2 hover:underline" to={`/eleves/${c.eleve}`}>Ouvrir la fiche et inscrire dans une classe</Link> : null}</p>
        ) : (
          <>
            <Champ label="Décision"><Choix value={f.statut} onChange={(e) => setF({ ...f, statut: e.target.value as Statut })}>
              <option value="nouvelle">Nouvelle</option><option value="contactee">Famille contactée</option><option value="acceptee">Acceptée</option><option value="attente">Liste d'attente</option><option value="refusee">Refusée</option>
            </Choix></Champ>
            <Champ label="Réponse à la famille" aide="Elle la lit en suivant sa demande avec son code."><Input value={f.reponse} maxLength={300} onChange={(e) => setF({ ...f, reponse: e.target.value })} placeholder="Venez au secrétariat avec l'extrait de naissance et le dernier bulletin." /></Champ>
            <Champ label="Note interne"><Input value={f.note} maxLength={300} onChange={(e) => setF({ ...f, note: e.target.value })} /></Champ>
          </>
        )}
        <DialogFooter>
          {!close && peutCreer && c.statut !== "refusee" ? (
            <Button type="button" variant="secondary" onClick={() => confirm(`Créer le dossier de ${c.prenom} ${c.nom} ? Vous l'inscrirez ensuite dans une classe depuis sa fiche.`) && agir(() => post(`/api/admissions/${c.id}`, {}), "Dossier élève créé. Inscrivez-le dans une classe depuis sa fiche.").then((ok) => ok && fermer())}>
              <UserPlus /> Créer le dossier élève
            </Button>
          ) : null}
          {close ? <Button type="button" onClick={fermer}>Fermer</Button> : <Button type="submit">Enregistrer</Button>}
        </DialogFooter>
      </form>
    </>
  );
}

type Page = { ecole: string; ville: string; ouvertes: boolean; message: string; niveaux: string[] };
type Suivi = { code: string; prenom: string; nom: string; niveau: string; statut: Statut; statut_libelle: string; reponse: string; cree_le: string };
const VIDE = { prenom: "", nom: "", sexe: "", date_naissance: "", niveau: "", ecole_origine: "", parent_nom: "", parent_lien: "mere", parent_telephone: "", parent_email: "", message: "" };

/** Page publique, sans compte : la famille demande une place, reçoit un code et suit la réponse de l'école. */
export function Preinscription() {
  const { data } = useQuery({ queryKey: ["admission-publique"], queryFn: () => api<Page>("/api/admissions/public") });
  const [mode, setMode] = useState<"depot" | "suivi">("depot");
  const [f, setF] = useState(VIDE);
  const [recu, setRecu] = useState("");
  const [code, setCode] = useState("");
  const [suivi, setSuivi] = useState<Suivi | null>(null);
  const [envoi, setEnvoi] = useState(false);
  const maj = (c: Partial<typeof VIDE>) => setF({ ...f, ...c });
  async function deposer(e: FormEvent) {
    e.preventDefault();
    setEnvoi(true);
    try { setRecu((await post<{ code: string }>("/api/admissions/public", f)).code); } catch (err) { toast.error(messageErreur(err)); } finally { setEnvoi(false); }
  }
  async function suivre(e: FormEvent) {
    e.preventDefault();
    setEnvoi(true);
    try { setSuivi(await post<Suivi>("/api/admissions/suivi", { code })); } catch (err) { toast.error(messageErreur(err)); } finally { setEnvoi(false); }
  }
  return (
    <div className="mx-auto min-h-dvh max-w-xl space-y-5 p-4 py-8">
      <div className="space-y-2 text-center">
        <span className="mx-auto grid size-12 place-items-center rounded-2xl bg-primary text-primary-foreground"><GraduationCap /></span>
        <h1 className="text-2xl font-semibold">Préinscription</h1>
        <p className="text-sm text-muted-foreground">{data ? `${data.ecole}${data.ville ? ` · ${data.ville}` : ""}` : ""}</p>
        {data?.message ? <p className="rounded-xl bg-primary-soft/60 px-4 py-2 text-sm">{data.message}</p> : null}
      </div>
      <div className="flex gap-2">
        {([["depot", "Demander une place"], ["suivi", "Suivre ma demande"]] as const).map(([v, l]) => (
          <button key={v} type="button" onClick={() => setMode(v)} className={cn("flex-1 rounded-lg px-3 py-2 text-sm font-medium", mode === v ? "bg-primary text-primary-foreground" : "bg-muted text-muted-foreground")}>{l}</button>
        ))}
      </div>
      {mode === "suivi" ? (
        <div className="space-y-4 rounded-2xl border border-border/80 bg-card p-5 shadow-carte">
          <form onSubmit={suivre} className="flex gap-2">
            <Input required value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} placeholder="Code de suivi (8 caractères)" className="font-mono tracking-widest" aria-label="Code de suivi" />
            <Button type="submit" disabled={envoi}>Voir</Button>
          </form>
          {suivi ? (
            <div className="space-y-2 text-sm">
              <p className="flex flex-wrap items-center gap-2"><span className="font-semibold">{suivi.prenom} {suivi.nom} · {suivi.niveau}</span><Pastille ton={TONS[suivi.statut]}>{suivi.statut === "inscrite" ? "Acceptée : dossier créé" : suivi.statut_libelle}</Pastille></p>
              <p className="text-muted-foreground">Demande déposée le {date(suivi.cree_le)}.</p>
              {suivi.reponse ? <p className="rounded-lg bg-muted/60 px-3 py-2">{suivi.reponse}</p> : <p className="text-muted-foreground">L'école n'a pas encore laissé de message. Elle vous appellera au numéro indiqué.</p>}
            </div>
          ) : null}
        </div>
      ) : recu ? (
        <div className="space-y-3 rounded-2xl border border-primary/40 bg-card p-5 text-center shadow-carte">
          <p className="font-semibold">Votre demande est bien arrivée.</p>
          <p className="text-sm text-muted-foreground">Notez ce code : il vous permet de suivre la réponse de l'école. Le secrétariat vous appellera.</p>
          <div className="select-all rounded-xl bg-muted py-3 font-mono text-xl font-bold tracking-widest">{recu}</div>
          <Button variant="secondary" onClick={() => { setRecu(""); setF({ ...VIDE, parent_nom: f.parent_nom, parent_telephone: f.parent_telephone, parent_lien: f.parent_lien }); }}>Inscrire un autre enfant</Button>
        </div>
      ) : !data ? <Squelette lignes={4} /> : !data.ouvertes ? (
        <EmptyState icon={GraduationCap} title="Les préinscriptions ne sont pas ouvertes" description="Contactez le secrétariat de l'école pour connaître les dates." />
      ) : (
        <form onSubmit={deposer} className="space-y-5 rounded-2xl border border-border/80 bg-card p-5 shadow-carte">
          <Section titre="L'enfant">
            <div className="grid gap-3 sm:grid-cols-2">
              <Champ label="Prénom"><Input required value={f.prenom} onChange={(e) => maj({ prenom: e.target.value })} autoComplete="off" /></Champ>
              <Champ label="Nom"><Input required value={f.nom} onChange={(e) => maj({ nom: e.target.value })} autoComplete="off" /></Champ>
              <Champ label="Fille ou garçon"><Choix required value={f.sexe} onChange={(e) => maj({ sexe: e.target.value })}><option value="">Choisir</option><option value="F">Fille</option><option value="M">Garçon</option></Choix></Champ>
              <Champ label="Date de naissance"><Input type="date" value={f.date_naissance} onChange={(e) => maj({ date_naissance: e.target.value })} /></Champ>
              <Champ label="Classe demandée"><Choix required value={f.niveau} onChange={(e) => maj({ niveau: e.target.value })}><option value="">Choisir</option>{data.niveaux.map((n) => <option key={n}>{n}</option>)}</Choix></Champ>
              <Champ label="École actuelle"><Input value={f.ecole_origine} onChange={(e) => maj({ ecole_origine: e.target.value })} /></Champ>
            </div>
          </Section>
          <Section titre="Le parent ou tuteur">
            <div className="grid gap-3 sm:grid-cols-2">
              <Champ label="Prénom et nom"><Input required value={f.parent_nom} onChange={(e) => maj({ parent_nom: e.target.value })} autoComplete="name" /></Champ>
              <Champ label="Lien avec l'enfant"><Choix value={f.parent_lien} onChange={(e) => maj({ parent_lien: e.target.value })}><option value="mere">Mère</option><option value="pere">Père</option><option value="tuteur">Tuteur légal</option><option value="autre">Autre</option></Choix></Champ>
              <Champ label="Téléphone"><Input required type="tel" value={f.parent_telephone} onChange={(e) => maj({ parent_telephone: e.target.value })} autoComplete="tel" placeholder="77 000 00 00" /></Champ>
              <Champ label="E-mail (facultatif)"><Input type="email" value={f.parent_email} onChange={(e) => maj({ parent_email: e.target.value })} autoComplete="email" /></Champ>
            </div>
            <Champ label="Un mot pour l'école (facultatif)"><textarea className={ZONE} maxLength={500} value={f.message} onChange={(e) => maj({ message: e.target.value })} /></Champ>
          </Section>
          <Button type="submit" className="w-full" disabled={envoi}>Envoyer la demande</Button>
          <p className="text-center text-xs text-muted-foreground">Ces informations ne servent qu'à traiter votre demande d'inscription dans cette école.</p>
        </form>
      )}
    </div>
  );
}
